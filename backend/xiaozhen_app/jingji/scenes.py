"""同一地标的独立任务。只借用原课包的公开数据和方法，不提交原课包、不动市场账。"""

import json
from math import ceil
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from ..shiyan import jiaojie, yinhang
from ..shiyan.kafei import juqing, luyou as coffee, shuju, suanfa, tishi
from . import career, service
from .luyou import Strict, session
from .round import get_round_state, open_round, settle_round

router = APIRouter(prefix='/api/jingji')
Objective = Literal['cash', 'relationship']


class Shift(Strict):
    orders: list[Annotated[int, Field(ge=0, le=600)]] = Field(min_length=7, max_length=7)
    staff: list[Annotated[int, Field(ge=1, le=6)]] = Field(min_length=7, max_length=7)
    accept: bool


class Risk(Strict):
    threshold: int = Field(ge=1, le=40)
    audit: int = Field(ge=0, le=2)
    objective: Objective


class ChooseStore(Strict):
    store: coffee.Store


@router.post('/coffee/store')
def choose_store(data: ChooseStore, request: Request):
    # 只改变该学生的默认入口；绝不在选店时新开、覆盖或结算实验。
    coffee.select_store(request.state.platform_xh, data.store)
    return {'store': data.store}


@router.post('/coffee/brief')
def briefing(request: Request):
    """同一门店的已公开小票与留出期，不开剧情档，不调用未来测试集。"""
    with session(request,write=False) as (db,owner,_):
        career.require(db, owner, request, 'trial')
    xh=request.state.platform_xh
    store=coffee.selected_store(xh)
    st={'xh':xh,'store':store}
    receipts=juqing.chapter_payload(st,'prologue')
    weekend=juqing.chapter_payload(st,'bet')['case']
    return dict(store=store,name=shuju.STORES[store]['name'], slips=receipts['slips'],
                letter=receipts['handover'], weekend=weekend, story=original(xh,'shift',store)['story'])


class Task(Strict):
    store: coffee.Store | None = None
    step: Literal['summary', 'open', 'save', 'seal', 'next'] = 'open'
    number: int = Field(default=0, ge=0)
    choice: Shift | Risk | None = None
    reason: str = Field(default='', max_length=180)


def original(xh, code, store):
    """读取旧清单，不调用 start，不从客户端接收学号或分数。"""
    if code == 'risk':
        b = jiaojie.bank_handover(xh)
        caption = '待制定审批政策'
        if b['started']:
            action = b.get('next_step') or f"三个月净收益 {b['profit']:g} 万元"
            caption = f"已签 {b['signed']}/{b['total']} · {action}"
        return {'credit': caption}
    info = juqing.summary(xh, store)
    story = '从序章开始'
    if info.get('finale'):
        story = '结局 · ' + info['finale']['title']
    elif info['started']:
        story = juqing.CH_TITLE.get(info['chapter'], '继续剧情')
    bench = '从门店账本开始'
    if coffee.state_path(coffee.SAVE, xh, store).exists():
        tasks = tishi.checklist(coffee.load(xh, store))
        todo = next((it['label'] for t in tasks for it in t['items'] if not it['ok']), '已完成')
        bench = f"已完成 {sum(t['done'] for t in tasks)}/{sum(t['total'] for t in tasks)} · {todo}"
    return dict(
        story=story,
        bench=bench,
        store=store,
        stores=[
            dict(id=k, name=v['name'], guest=v['guest'], feature=v['feature'])
            for k, v in shuju.STORES.items()
        ],
    )


def shift_case(xh, number, store):
    data = coffee.data_of(xh, store)
    # 工作台保险箱外的完整自然周。留末周做历史回放；绝不使用测试集和未来模拟营业数据。
    visible = data.parts('sales')[-1]
    end = len(visible) - (visible.index[-1].dayofweek + 1) % 7 - (number - 1) % 26 * 7
    series = visible.iloc[end - 63 : end]
    sales = [int(n) for n in series]
    econ = suanfa.ECON
    store = shuju.STORES[data.store]
    case = dict(
        store=store['name'],
        guest=store['guest'],
        price=int(econ['price']),
        cost=int(econ['cost']),
        wage=int(econ['staff_cost']),
        cap=econ['cap'][data.store],
        weeks=[sales[i : i + 7] for i in range(0, 56, 7)],
        first=str(series.index[0].date()),
        dates=[str(d.date()) for d in series.index[-7:]],
        day=(number * 3 + 1) % 7,
        booking=[45, 60, 35][(number - 1) % 3],
        deal=16,
        penalty=5,
    )
    return dict(case=case, actual=sales[-7:])


def shifts(c, actual, choice):
    """先履约，再接待散客。先扣产能流失，再扣缺料，不重复归因。"""
    days = []
    for i, walk in enumerate(actual):
        group = c['booking'] if choice.accept and i == c['day'] else 0
        orders, staff = choice.orders[i], choice.staff[i]
        demand = walk + group
        ready = min(staff * c['cap'], demand)
        sold = min(orders, ready)
        served = min(group, sold)
        profit = (
            served * c['deal']
            + (sold - served) * c['price']
            - c['cost'] * orders
            - c['wage'] * staff
            - c['penalty'] * (group - served)
        )
        days.append(
            dict(
                walk=walk,
                group=group,
                sold=sold,
                served=served,
                waste=orders - sold,
                queue=demand - ready,
                stockout=ready - sold,
                profit=profit,
            )
        )
    return days


def shift_result(state, choice):
    c = state['case']

    def run(plan):
        return shifts(c, state['actual'], plan)

    days = run(choice)

    def profit(rows):
        return sum(d['profit'] for d in rows)

    last = c['weeks'][-1]
    base = Shift(orders=last, staff=[max(1, min(6, ceil(v / c['cap']))) for v in last], accept=False)
    baseline = profit(run(base))
    other = profit(run(choice.model_copy(update={'accept': not choice.accept})))
    total = profit(days)
    waste, queue, stockout = [sum(d[k] for d in days) for k in ('waste', 'queue', 'stockout')]
    note = (
        f"排班回放 · {c['store']}：报废 {waste} 杯，产能流失 {queue} 杯，缺料流失 {stockout} 杯。"
        f"同样备货排班，{'接单' if choice.accept else '拒单'}比反向选择的利润差为 {total-other:+} 元。"
    )
    return dict(days=days, profit=total, baseline=baseline, other=other, note=note)


# 回访成本按每笔批准贷款计，单位为万元；减损率、处置费用率都是教学假设。
AUDITS = [
    dict(title='常规', cost=0, cut=0),
    dict(title='电话回访', cost=0.04, cut=15),
    dict(title='上门核验', cost=0.10, cut=30),
]


def risk_case(xh, number):
    curve, _, _, auc = yinhang.portfolio(xh)
    signed = yinhang.read(yinhang.state_path(xh))
    return dict(
        case=dict(
            curve=list(curve.values()),
            auc=auc,
            base=signed['threshold'] or 12,
            signed=bool(signed['threshold']),
            objective=signed.get('objective', 'cash'),
            stress=[25, 10, 40][(number - 1) % 3],
            audits=AUDITS,
        )
    )


def risk_result(state, choice):
    c = state['case']

    def simulate(threshold, audit):
        m = c['curve'][threshold - 1]
        a = c['audits'][audit]
        fee = round(m['approved'] * a['cost'], 2)
        loss = round(m['loss'] * (100 + c['stress']) * (100 - a['cut']) / 10000, 2)
        cash = round(m['gain'] - loss - fee, 2)
        value = round(cash - (m['opportunity'] if choice.objective == 'relationship' else 0), 2)
        return dict(
            threshold=threshold,
            approved=m['approved'],
            bad=m['bad'],
            missed=m['fp'],
            cost=fee,
            loss=loss,
            cash=cash,
            value=value,
            opportunity=m['opportunity'],
        )

    selected = simulate(choice.threshold, choice.audit)
    baseline = simulate(c['base'], 0)
    other = simulate(choice.threshold, 0)
    best = max((simulate(t, choice.audit) for t in range(1, 41)), key=lambda x: x['value'])
    note = (
        f"授信复核 · 验证集阈值 {choice.threshold}%，批出 {selected['approved']} 笔，其中违约 {selected['bad']} 笔，"
        f"错拒 {selected['missed']} 笔。{c['audits'][choice.audit]['title']}后压力净收益 {selected['cash']:g} 万元。"
    )
    return dict(selected=selected, baseline=baseline, other=other, best=best, note=note)


def present(row, latest):
    state = row['state']
    return dict(number=row['round_no'], latest=latest, **{k: v for k, v in state.items() if k != 'actual'})


@router.post('/scene/{code}')
def scene(code: Literal['shift', 'risk'], data: Task, request: Request):
    xh = request.state.platform_xh
    key = 'scene-' + code
    store = data.store
    if code == 'shift':
        # 原客户端没有店号，其已打开的单据始终指向学号默认店。
        if data.step == 'summary' and store is None:
            store = coffee.selected_store(xh)
        store = coffee.store_id(xh, store)
        if store != shuju.store_of(xh):
            key += '-' + store
    elif store is not None:
        raise HTTPException(422, '银行任务不按咖啡门店分组。')
    with session(request, write=False) as (db, owner, _):
        room = service.room_for(owner, key)
        row = get_round_state(db, room)
        number = row.get('round_no', 0)
        if data.step == 'summary':
            prev = service.latest(db, owner, key)
            return dict(
                number=number,
                status=row.get('status', 'new'),
                note=prev.get('result', {}).get('note'),
                **original(xh, code, store),
            )
        if data.step == 'open' and (row or data.number):
            target = get_round_state(db, room, data.number) if data.number else row
            if not target:
                raise HTTPException(404, '未找到该份任务单。')
            return present(target, number)
    # 建模和取历史样本不占用写锁。拿锁后复查轮次，以免并发生成两份任务单。
    if data.step in ('open', 'next'):
        if data.step == 'next' and (row.get('status') != 'closed' or data.number != number):
            raise HTTPException(409, '请先完成当前任务。')
        fresh = shift_case(xh, number + 1, store) if code == 'shift' else risk_case(xh, number + 1)
    with session(request) as (db, owner, _):
        row = get_round_state(db, room)
        if data.step == 'open' and row:
            return present(row, row['round_no'])
        if data.number != row.get('round_no', 0) or (not row and data.step != 'open'):
            raise HTTPException(409, '任务进度已变化，请重新打开。')
        if data.step in ('open', 'next'):
            return present(open_round(db, room, state=fresh), number + 1)
        if not isinstance(data.choice, Shift if code == 'shift' else Risk):
            raise HTTPException(422, '请检查任务单的决策字段。')
        state = row['state']
        choice = data.choice.model_dump()
        if row['status'] == 'closed':
            if data.step == 'seal' and choice == state['choice'] and data.reason == state['reason']:
                return present(row, number)
            raise HTTPException(409, '这份任务单已经封存。')
        state.update(choice=choice, reason=data.reason)
        if data.step == 'save':
            db.execute(
                'UPDATE rounds SET state=? WHERE room=? AND round_no=?',
                (json.dumps(state, ensure_ascii=False), room, number),
            )
        else:
            if len(data.reason) < 4:
                raise HTTPException(422, '请写下判断依据。')
            state['result'] = (shift_result if code == 'shift' else risk_result)(state, data.choice)
            row = settle_round(db, room, number, lambda *_: (state, []))
        return present(row, number)
