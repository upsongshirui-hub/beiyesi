"""E-02/03/04 与 D-03：大厅单人课，复用经营日历、回执和学习证据，不改动正式市场。"""
from __future__ import annotations

from math import exp
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import depth, market, pricing, service
from .npc_econ import laogu_next_price
from .round import closed_rounds, get_round_state, issue_initial, open_round, settle_round

Code = Literal['E-02', 'E-03', 'E-04', 'D-03']


class Decision(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Supply(Decision):
    quantity: int = Field(ge=0, le=80)
    quote: int = Field(ge=30, le=80)
    contract: bool


class Approval(Decision):
    ratio: float = Field(ge=-100, le=100, allow_inf_nan=False)
    credit: Literal[1000, 1800, 3000, 5000]


class Pricing(Decision):
    beach: int | None = Field(default=None, ge=18, le=20)
    pier: int | None = Field(default=None, ge=16, le=18)
    price: int = Field(ge=16, le=20)
    portions: int = Field(ge=500, le=1500)
    shifts: Literal[1, 2, 3]


def supply_case(last):
    case = last['result']['next'] if last else dict(stock=10, cash=3300, previous=50, missing=0, orders=[20, 15, 15])
    suggested = laogu_next_price(case['previous'], 40, case['stock'], case['missing'])
    return {**case, 'suggested': suggested}


def supply(case, plan: Supply):
    price = plan.quote
    purchase = plan.quantity * (38 if plan.contract else 40)
    if abs(price - case['previous']) > 15:
        raise HTTPException(422, '报价每次最多变动 15 小镇币。')
    if purchase > case['cash'] or (plan.contract and plan.quantity < 50):
        raise HTTPException(422, '不能超出现金预算，锁价合同至少采购 50 公斤。')
    orders = [max(0, round(base - (price - 50) * elasticity))
              for base, elasticity in [(20, .5), (15, .3), (15, .2)]]
    stock = case['stock'] + plan.quantity
    fills = market.allocate([q * 1000 for q in orders], stock * 1000, 0)
    sold = sum(fills) // 1000
    remaining, missing = stock - sold, sum(orders) - sold
    storage, penalty = remaining, missing * 4
    income = price * sold
    cash = case['cash'] + income - purchase - storage - penalty
    return dict(orders=orders, allocations=fills, sold=sold, income=income, purchase=purchase,
                storage=storage, penalty=penalty, flow=cash - case['cash'],
                passed=missing <= 5 and remaining <= 20 and cash >= 0,
                next=dict(stock=remaining, cash=cash, previous=price, missing=missing, orders=orders))


NPC = 'npc:harbor-roastery'


def approval_case(week, last=None):
    # 独立烘焙坊的单据，不能从实习生的门店、试营业或上一局拼接。
    opening = market.initial()
    previous_credit = None
    if last and last['case'].get('borrower') == NPC:
        previous_credit = last['choice']['credit']
        opening = dict(last['case']['next_opening'], credit=previous_credit * 100)
    plan = dict(beans=20000, fresh=1000, shifts=2, price=18)
    result = market.compute(opening, plan, week)
    following = result['next']
    return dict(source=f'NPC 港湾烘焙坊 · 独立教学卷宗 · 第 {week} 轮', borrower=NPC,
                previous_credit=previous_credit, purchase_price=opening['price'], profit=result['profit'], revenue=result['revenue'], cost=result['cost'],
                fixed=result['paid_fixed'], due=result['due'], cash=following['cash'],
                stock=following['stock'], price=following['price'], sold=result['sold'],
                arrears=following['arrears'], next_opening={k:v for k,v in following.items() if k!='credit'})


def approve(case, plan: Approval):
    if case.get('borrower') != NPC:
        raise HTTPException(403, '不可签批本人、关联方或来源不明的申请。')
    flow = case['revenue'] - case['cost'] - case['fixed']
    ratio = flow / case['due']
    standard = market.credit_for(flow, case['due']) // 100
    stock = dict(case, credit=plan.credit * 100)
    return dict(ratio=round(ratio, 4), standard=standard, flow=flow,
                stress=flow - round(case['revenue'] * .15), capacity=market.affordable(stock, 1500),
                passed=abs(ratio - plan.ratio) <= .005001 and standard == plan.credit)


# 人数、预算、价格敏感度、三店偏好（已含距离和等待成本）。不买选项独立存在。
GROUPS = [(1500, 18, .60, (1.6, .7, .9)), (1200, 21, .32, (.9, 1.7, .6)), (900, 24, .18, (.5, .6, 1.8))]


RIVAL_PRICES = (19, 17)
RIVAL_LIMITS = (1050, 1100)


def competition_case(last):
    case = dict(source='固定客群池 · 3,600 人', rivals=list(RIVAL_PRICES))
    if last:
        previous = last['case'].get('rivals', RIVAL_PRICES)
        sales = last['result']['sales'][1:]
        # 供不应求上调，售出不足 85% 下调。限制在初价上下 1，避免三轮内价格跑偏。
        for i, (sold, capacity) in enumerate(zip(sales, RIVAL_LIMITS)):
            delta = 1 if sold == capacity else -1 if 100 * sold < 85 * capacity else 0
            base = RIVAL_PRICES[i]
            case['rivals'][i] = min(base + 1, max(base - 1, previous[i] + delta))
        case.update(last_sales=sales, last_prices=previous)
        if last['choice'].get('beach') is not None and last['choice'].get('pier') is not None:
            case['expected'] = [last['choice']['beach'], last['choice']['pier']]
    return case


def compete(price: int, portions: int, shifts: int, rivals=RIVAL_PRICES):
    prices = [price, *rivals]
    limits = [min(portions, market.SHIFTS[shifts][0]), *RIVAL_LIMITS]
    # 行：首选；列：最终成交店或离场。先满足所有首选，剩客最多再选一次。
    matrix = [[0] * 4 for _ in range(4)]
    weights, requests = [], []
    for count, budget, slope, prefs in GROUPS:
        w = [round(10000 * exp(pref - slope * (cost - 18))) if cost <= budget else 0
             for cost, pref in zip(prices, prefs)] + [10000]
        weights.append(w)
        requests.append(market.allocate(w, count, 0))
    first = [sum(row[i] for row in requests) for i in range(4)]
    matrix[3][3] = first[3]
    spare = [max(0, limits[i] - first[i]) for i in range(3)]
    second = [[0] * 3 for _ in range(3)]
    for src, limit in enumerate(limits):
        accepted = market.allocate([r[src] for r in requests], limit, src)
        matrix[src][src] = sum(accepted)
        for group, served in enumerate(accepted):
            extra = requests[group][src] - served
            options = [w if target == 3 or spare[target] else 0 for target, w in enumerate(weights[group])]
            alternative = market.allocate(options, extra, group)
            for dest in range(3):
                second[src][dest] += alternative[dest]
    for dest, free in enumerate(spare):
        for src, volume in enumerate(market.allocate([row[dest] for row in second], free, dest)):
            matrix[src][dest] += volume
    for src in range(3):
        matrix[src][3] = first[src] - sum(matrix[src])
    sales = [sum(row[i] for row in matrix) for i in range(3)]
    left = sum(row[3] for row in matrix)
    profit = price * sales[0] - portions * 6 - market.SHIFTS[shifts][1] // 100
    return dict(first=first, sales=sales, left=left, matrix=matrix, profit=profit,
                passed=abs(sales[0] - portions) <= 150 and sales[0] >= 800)


def _open(db, owner, room, code, week, last=None, course=None):
    if code == 'D-03':
        case = pricing.pricing_case(db, owner, last, course)
    elif code == 'E-02':
        case = supply_case(last)
    elif code == 'E-03':
        case = approval_case(week, last)
    else:
        case = competition_case(last)
    open_round(db, room, {'total_rounds': 3}, state=dict(code=code, week=week, case=case, course=course))


def run(db, owner, code, data):
    room = service.room_for(owner, code)
    current = get_round_state(db, room)
    if (code == 'E-03' and current.get('status') == 'open'
            and current['state']['case'].get('borrower') != NPC):
        if data.step != 'open':
            raise HTTPException(409, '旧案卷已停用，请重新进入领取独立客户资料。')
        # 旧版尚未签批的本人流水只能作为历史快照。保留旧件，但不得从中推导新授信。
        import json
        state = current['state']
        state['legacy_case'] = state['case']
        state['case'] = approval_case(state['week'])
        db.execute('UPDATE rounds SET state=? WHERE room=? AND round_no=?',
                   (json.dumps(state, ensure_ascii=False), room, current['round_no']))
    course = depth.resolve(db, owner, code, data, current)
    if data.step == 'open':
        if depth.begin(db, current, course):
            issue_initial(db, owner)
            _open(db, owner, room, code, 1, course=course)
    else:
        current = service.require_round(db, owner, code, data.round_no)
        state, number = current['state'], data.round_no
        week = state['week']
        if data.step in ('preview', 'run'):
            if code != 'D-03' or current['status'] != 'open':
                raise HTTPException(409, '这张单据不能试算。')
            try:
                draft = pricing.Grid.model_validate(data.choice)
            except ValidationError as exc:
                raise HTTPException(422, '请填写完整的价格表。') from exc
            result = pricing.evaluate(state['case'], draft, week, preview=True, stress=data.stress)
            if data.step == 'run':
                delta = result['revenue'] - result['baseline']
                stress = result['comparison']['stress']['revenue']
                summary = f"比统一价增收 {delta:+}，转店 {result['lost']} 人。敏感占比改为 {data.stress}% 时收入 {stress}。"
                result['run'] = depth.record(db, current, code, data, data.choice, summary)
            return result
        if data.step == 'next':
            if current['status'] != 'closed':
                raise HTTPException(409, '请先提交本轮判断。')
            _open(db, owner, room, code, week % 3 + 1, state if week < 3 else None, course)
        elif current['status'] == 'closed':
            if code == 'D-03' and state.get('course'):
                if (state.get('verdict') != data.verdict or state.get('hypothesis','') != data.hypothesis or
                        (state.get('run') and state['run']['params']['stress'] != data.stress)):
                    raise HTTPException(409, '已封存的检验记录不可改写。')
            if data.choice != state['choice'] or data.reason != state['reason']:
                raise HTTPException(409, '这张单据已封存，不能改写。')
        else:
            try:
                plan = {'E-02': Supply, 'E-03': Approval, 'E-04': Pricing, 'D-03': pricing.Grid}[code].model_validate(data.choice)
            except ValidationError as exc:
                raise HTTPException(422, '请检查数值范围与决策选项。') from exc
            if len(data.reason) < (15 if code == 'D-03' else 2):
                raise HTTPException(422, '请填写判断依据。')
            if code == 'D-03':
                result = pricing.evaluate(state['case'], plan, week, stress=data.stress)
                depth.confirm(code, state, data, data.choice)
                if week == 2:
                    result['concerns'] = [
                        ('已列入复核：' if answer=='需审查' else '判为合理，仍需说明：')+note
                        for answer, note in zip(plan.ethics, [
                            '雨天涨价应以可核实的配送成本为依据，并提前公示。',
                            '表中未区分新老客。不可从同一时段价格推断针对老客的差别定价。',
                            '忙时调价要比较排队成本和可替代方案，不能仅以赶时间为理由。'])]
            elif code == 'E-02':
                result = supply(state['case'], plan)
            elif code == 'E-03':
                result = approve(state['case'], plan)
            else:
                rivals = state['case'].get('rivals', RIVAL_PRICES)
                result = compete(plan.price,plan.portions,plan.shifts,rivals=rivals)
                result['baseline'] = compete(18, plan.portions, plan.shifts, rivals)['sales'][0]
            state.update(choice=plan.model_dump(exclude_unset=True), reason=data.reason, result=result)
            if week == 3:
                passed = sum(get_round_state(db, room, i)['state']['result']['passed'] for i in [number-2, number-1])
                state['qualified'] = passed + result['passed'] >= 2
            settle_round(db, room, number, lambda *_: (state, []))
    def present(row):
        row['state'].pop('legacy_case', None)
        return service.public_round(row)
    return dict(current=present(get_round_state(db, room)), wallet=service.wallet(db, owner),
                history=[present(r) for r in closed_rounds(db, room)])
