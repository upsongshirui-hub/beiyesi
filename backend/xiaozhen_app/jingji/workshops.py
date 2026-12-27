"""单人专题课：以本人的封存单据或显式规则代理为基线，不改写正式市场。"""

import json
from math import isfinite
import random
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from . import analysis_recipe, career, depth as course, labs, market, service, topics
from .luyou import Strict, session
from .service import latest
from .round import closed_rounds, get_round_state, issue_initial, open_round, settle_round

router = APIRouter(prefix='/api/jingji')


class Work(Strict):
    step: Literal['open', 'preview', 'seal', 'review', 'next', 'run'] = 'open'
    depth: course.Depth | None = None
    verdict: course.Verdict | None = None
    number: int = Field(default=0, ge=0)
    choice: dict[str, int | float] = Field(default_factory=dict, max_length=32)
    reason: str = Field(default='', max_length=500)
    hypothesis: str = Field(default='', max_length=180)
    dataset: Literal['auto','teaching','formal','same'] = 'auto'


def baseline(db, owner, minimum, dataset='auto'):
    for mode, name in [('solo', '本人正式经营'), ('trial', '本人试玩')]:
        if dataset=='teaching' or (dataset=='formal' and mode!='solo'):
            continue
        records = closed_rounds(db, service.room_for(owner, mode))
        if mode == 'trial' and records:
            records = records[-records[-1]['state']['week'] :]
        if len(records) >= minimum:
            return name, [r['state'] for r in records[-8:]]
    if dataset=='formal':
        raise HTTPException(409,f'正式经营至少需要 {minimum} 周封存记录。请先经营或改用教学副本。')
    # 不拿别人的档案拼样本，缺少历史时重放同一版本的单店规则。
    rows = []
    opening = market.initial()
    for i, price in enumerate([18, 18, 19, 19, 18, 19, 19, 18], 1):
        plan = dict(beans=20000, fresh=1000, shifts=2, price=price)
        result = market.compute(opening, plan, i)
        rows.append(dict(week=i, opening=opening, decision=plan, result=result))
        opening = result['next']
    return ('规则代理 · 教学副本（自主选用）' if dataset == 'teaching' else '规则代理 · 教学副本（本人记录不足）'), rows


def extract(s):
    r = s['result']
    n = r['next']
    return dict(
        week=s['week'],
        price=s['decision']['price'],
        sold=r['sold'], demand=r.get('demand', r['sold']),
        beans=s['opening']['price'] / 100,
        profit=r['profit'] / 100,
        flow=r['flow'] / 100,
        credit=n['credit'] / 100,
        sales=r['revenue'] / 100,
        cost=r['cost'] / 100,
        fixed=r['paid_fixed'] / 100,
        due=r['due'] / 100,
        cash=n['cash'] / 100,
        stock=n['stock'],
        book=n['book'] / 100,
        quote_cents=n['price'],
        arrears=(n['arrears'] + n.get('payable', 0)) / 100,
        orders=round((r['beans'] + r['peers']) / 1000, 2),
    )


def bank_case(db, owner, code):
    # 三类银行业务都从非关联案卷取数；不把本人的融资选择伪造为应收凭证。
    reports = closed_rounds(db, service.room_for(owner, 'E-03'))
    files = [r for r in reports[-3:] if r['state']['case'].get('borrower') == labs.NPC]
    links = []
    if files:
        approval = files[-1]['state']
        invoice = approval['case']
        source = f"本人签批第 {files[-1]['round_no']} 份 · {invoice['source']}"
        links.append(f"此前你批了 {approval['choice']['credit']}，填写的覆盖倍数为 {approval['choice']['ratio']}。核对同一原件，不批本店贷款。")
    else:
        invoice = labs.approval_case(1)
        source = invoice['source']
    c = dict(source=source, borrower=labs.NPC, links=links)
    if code == 'S3-D':
        c['claim'] = 4000
        c['source'] = 'NPC 港湾烘焙坊 · 独立原料应收凭证'
        c['links'] = ['已交货且验收的凭证 A 与其副本只能使用一次。不是本人门店的扩建计划。']
    if code == 'S3-B':
        history = [r['state'] for r in files]
        cases = [s['case'] for s in history] or [invoice]
        c['weeks'] = [dict(week=i+1, price=18, sold=r['sold'], beans=r.get('purchase_price',r['price'])/100,
                           profit=r.get('profit',r['revenue']-r['cost']-r['fixed'])/100,
                           flow=(r['revenue']-r['cost']-r['fixed'])/100, sales=r['revenue']/100,
                           credit=history[i]['choice']['credit'] if history else 5000) for i,r in enumerate(cases)]
        c['npl'] = 100 * sum(r['arrears'] > 0 for r in cases) / len(cases)
        c['links'].append(f"样本中欠付周占 {c['npl']:.2f}%，作为中性风险代理。利率是外部情景，并非你有权变更的基准利率。")
    else:
        c['weeks'] = [dict(sales=invoice['revenue']/100, cost=invoice['cost']/100,
                           fixed=invoice['fixed']/100, due=invoice['due']/100, cash=invoice['cash']/100,
                           stock=invoice['stock'], quote_cents=invoice['price'],
                           flow=(invoice['revenue']-invoice['cost']-invoice['fixed'])/100)]
    return c


def create_case(db, owner, code, number, dataset='auto', path=None):
    minimum = {'S2-D': 3, 'S3-B': 3, 'D-04': 4, 'D-01': 3, 'S5-A': 3, 'S4-A': 3, 'S2-A': 2}.get(code, 1)
    if code.startswith('S3-'):
        return bank_case(db, owner, code)
    segment = latest(db, owner, 'D-01') if code == 'D-04' else {}
    if path and path != segment.get('course'):
        segment = {}
    reuse = path and segment
    if not reuse:
        source, rows = baseline(db, owner, minimum, dataset if code in ('D-01','D-04') else 'auto')
    if code == 'S2-D':
        # 与正式月报使用同一自然四周段，决不拿上月的周或预测补足本月。
        if source == '本人正式经营':
            month = (rows[-1]['week'] - 1) // 4
            rows = [r for r in rows if r['week'] > month * 4]
            source += f' · 第 {month+1} 月' + ('（未满月，仅已结算周）' if len(rows) < 4 else '')
        else:
            rows = rows[-4:]
        if source == '本人试玩' and len(rows) == 3:
            # 试营业只有三轮。按学生最后一份订单续算第四周，绝不写入经营账，也不混作实绩。
            last = rows[-1]
            opening, plan = last['result']['next'], last['decision']
            rows.append(dict(week=4, opening=opening, decision=plan, result=market.compute(opening, plan, 4)))
            source += '前三周 + 按第三周方案续算的第四周（非实绩）'
    if reuse:
        source, weeks = segment['case']['source'], segment['case']['weeks']
    else:
        weeks = [extract(x) for x in rows]
    c = dict(source=source, weeks=weeks, links=[])
    rng = random.Random(f'{owner}:{code}:{number}')
    if code == 'S2-A':
        last = weeks[-1]
        c['links'].append(f'林晓：第 {last["week"]} 周卖出 {last["sold"]} 杯，现金 {last["cash"]}、可借 {last["credit"]}。调价后先看产能，再判断客流能否转为收入。')
    if code == 'S2-D':

        def total(key):
            return round(sum(r['result'][key] for r in rows) / 100, 2)

        used = round(
            total('beans_cost') + (rows[0]['opening']['book'] - rows[-1]['result']['next']['book']) / 100, 2
        )
        supplier_credit = sum(x['result'].get('payable',0) for x in rows) / 100
        supplier_paid = sum(x['result'].get('supplier_paid',0) for x in rows) / 100
        # 现金桥表取全部真实收付。教学制证只抽部分业务，不能拿练习分录汇总充当总账。
        c['bridge'] = []
        for row in rows:
            r = row['result']
            draw = r.get('principal', 0)
            before = row['opening']['cash'] - draw
            advance = r['advance'] - r['repaid']
            c['bridge'].append([row['week'], before/100, r['profit']/100, r['flow']/100, draw/100,
                                advance/100, r['paid']/100, r['next']['cash']/100])
        c['docs'] = [
            ['咖啡豆入库 · 现付', round(total('beans_cost')-supplier_credit,2), 0, 5],
            ['销售收款', total('revenue'), 5, 1],
            ['支付租薪', total('paid_fixed'), 2, 5],
            ['周转垫款', total('advance'), 5, 3],
            ['鲜料消耗与报废', total('fresh_cost'), 4, 5],
            ['结转存豆', used, 4, 0],
        ]
        if supplier_credit:
            c['docs'].append(['验收赊购咖啡豆', supplier_credit, 0, 8])
        if supplier_paid:
            c['docs'].append(['偿还应付豆款', supplier_paid, 8, 5])
        for row in rows:
            if row['result'].get('principal'):

                principal, interest = row['result']['principal']/100, row['result']['interest']/100
                c['docs'].extend([[f'第{row["week"]}周经营贷到账', principal, 5, 3],
                                  [f'第{row["week"]}周计提利息', interest, 6, 7]])
                c['links'].append(f'正式放款凭证 loan-{row["week"]}：到账 {principal:g}，本期利息 {interest:g}。利息已计入净利润，勿重复扣除。')
        if financing := latest(db, owner, 'S2-C'):
            method = topics.LOANS[financing['choice']['method']]
            c['links'].append(f"{financing['_reference']} · " + f'上环选择{method}。扩建尚未实际发生，不要把融资计划计入本月凭证。')
    elif code == 'S2-B':
        if menu := latest(db, owner, 'S2-A'):
            sold = sum(item[4] for item in menu['result']['rows'])
            c['menu_sales'] = sold
            c['links'].append(
                f"{menu['_reference']} · " + f'沿用你调价后第二周三款饮品合计销量 {sold} 杯，作为促销前的单周基准。下表为调价前历史。'
            )
    elif code == 'S2-C':
        last = rows[-1]
        c['one_time_due'] = round((last['result']['due'] - market.DEBT) / 100, 2)
        c['next_extra_due'] = round((last['result']['next']['arrears'] + last['result']['next'].get('payable', 0)) / 100, 2)
        c['deferred_last'] = last['result'].get('payable',0) / 100
        c['links'].append(f"末周已到期的额外款项 {c['one_time_due']} 不重复扣；下周在常规 1,700 外另付已结转欠款及应付 {c['next_extra_due']}，只计一次。后续基准按现付采购测算。")
        if promotion := latest(db, owner, 'S2-B'):
            gain = sum(8 * row[2] - row[1] for row in promotion['result']['rows'])
            c['campaign_gain'] = gain
            c['links'].append(
                f"{promotion['_reference']} · " + f'期初现金 {weeks[-1]["cash"]}，加上上环促销净贡献 {gain:+}。只计一次，不推高未来每周收入。'
            )
    elif code in ('S4-A', 'S4-B'):
        supply = latest(db, owner, 'S4-A')
        if code == 'S4-A':
            series = closed_rounds(db, service.room_for(owner, 'E-02'))
            opening = 10
            if series and series[-1]['state']['week'] == 3:
                records = [r['state'] for r in series[-3:]]
                c['weeks'] = [
                    dict(week=r['week'], orders=sum(r['result']['orders']), beans=r['choice']['quote'])
                    for r in records
                ]
                c['source'] = '本人最近三轮挂牌报价和门店订单'
                opening = records[-1]['result']['next']['stock']
                c['last_quote'] = records[-1]['choice']['quote']
                c['links'].append(
                    '以上期成交前的三店总订量估计需求；相对末轮报价每涨 1 小镇币，预计少订 1 公斤。'
                )
            if forecast := latest(db, owner, 'D-01'):
                store = forecast['case']['weeks'][-1]
                cups = forecast['choice']['forecast'] / store['price']
                c['links'].append(f"{forecast['_reference']} · {forecast['case']['source']}营收预测 {forecast['choice']['forecast']}，"
                                  f"按末周价格 {store['price']} 折算单店约 {cups*.02:.2f} kg 用豆，未扣存货。三店总订量还受同行订单影响，不将单店直接替换三店需求。")
            if supply:
                c['links'].append(f"{supply['_reference']} · 结余 {supply['result']['stock']} kg 转入本轮。")
            c['stock'] = supply.get('result', {}).get('stock', opening)
            if number > 2:
                prior = get_round_state(db, service.room_for(owner, code), number - 2)['state']['choice']
                c['stock'] += prior['qty'] * prior['delivery']
            c['incoming'] = supply['choice']['qty'] * supply['choice']['delivery'] if supply else 0
            c['links'].append(f"本期可用库存 {c['stock']} kg（含到期期货），另有上一份在途 {c['incoming']} kg 将于下期到货。")
        else:
            order = supply.get('choice', {}).get('qty', 0)
            c['quantity'] = order or 50
            c['source'] = '本人补货计划 · 教学汇率' if order else '规则代理 · 教学运输订单与汇率'
            c['links'].append(
                (supply['_reference'] + ' · 沿用 S4-A 订量' if order else '无正订量，使用教学运输订单') + f"：{c['quantity']} kg。"
            )
            fx = [7.2]
            for i in range(4):
                fx.append(round(fx[-1] * rng.uniform(0.95, 1.05), 4))
            c.update(fx=fx, event=rng.random())
    elif code in ('S5-A', 'S5-B'):
        advice = latest(db, owner, 'D-02')
        if advice.get('review'):
            c['links'].append(advice['_reference'] + ' · 我的政策建议：' + advice['review'])
        dashboard = latest(db, owner, 'D-04')
        if dashboard.get('review'):
            c['links'].append(dashboard['_reference'] + ' · 我的分析与建议：' + dashboard['review'])
        if code == 'S5-B':
            policy = latest(db, owner, 'S5-A')
            c['policy'] = [policy['choice'][key] for key in ('sub', 'tax', 'rate')] if policy else [4, 2, 0]
            if policy:
                c.update(weeks=policy['case']['weeks'], source=policy['case']['source'] + ' · 沿用 S5-A 基线')
                c['links'].append(policy['_reference'] + ' · A 组使用本人已封存的 S5-A 政策。')
            else:
                c['links'].append('尚无 S5-A 决策，使用示例政策。')
    elif code == 'D-02':
        competition = latest(db, owner, 'E-04')
        c['source'] = '规则代理 · 平台佣金模型'
        if competition:
            sold = competition['result']['sales'][0]
            price = competition['choice']['price']
            profit = competition['result']['profit']
            c.update(store_price=price, store_sales=sold, store_profit=profit)
            c['links'].append(
                f"{competition['_reference']} · " + f'三店竞争中你以 {price} 售出 {sold} 杯，利润 {profit}。若所有订单原价转入平台，佣金将如何改变利润？'
            )
    elif code == 'D-04':
        if segment:
            c['links'].append(
                f"{segment['_reference']} · 分群环节：你的预测为 {segment['choice']['forecast']}，模型预测为 {segment['result']['model']}。核对两次预测所用的时间窗口。"
            )
        if (pricing := latest(db, owner, 'D-03')) and (not path or path == pricing.get('course')):
            result = pricing['result']
            c['links'].append(
                f"{pricing['_reference']} · 上次算法定价比固定价格的营收变化 {result['revenue']-result['baseline']:+}，流失 {result['lost']} 杯需求。模拟结果不混入下面的经营时序。"
            )
    elif code == 'D-01':
        customers = []
        for i in range(240):
            freq = rng.randint(1, 8)
            value = sum(rng.choice(weeks)['price'] for _ in range(freq))
            customers.append([i + 1, rng.randint(0, 8 - freq), freq, value, rng.randint(0, freq)])
        c['customers'] = customers
    if code == 'D-04' and reuse:
        c['links'].append('沿用本次分群委托的周账快照。三轮定价只作对照，不当成新营业额。')
    if code in ('D-01', 'D-04'):
        start = weeks[-1]['week'] + 1
        end = start + (code == 'D-04')
        if source == '本人正式经营' and end <= 16:
            c['targets'] = list(range(start, end + 1))
            c['links'].append(
                '先封存预测，再完成正式经营第 '
                + '、'.join(map(str, c['targets']))
                + ' 轮，返回此处核对实际销售额。'
            )
        else:
            c['links'].append('本次仅与教学模型对比。基于本人正式经营且后续轮次充足时，可追踪预测误差。')
    if code in ('S2-B', 'S2-A', 'S2-C'):
        link = {'S2-B': 'D-01', 'S2-A': 'D-03', 'S2-C': 'S2-B'}[code]
        prior = latest(db, owner, link)
        if prior:
            if link == 'D-03':
                prices = prior['choice']['prices'].values()
                c['links'].append(f'本人 D-03 价格范围 {min(prices)}–{max(prices)}。')
            elif link == 'D-01':
                c['links'].append(
                    'D-01 · 我的分群：' + '、'.join(f'{r[0]} {r[1]} 人' for r in prior['result']['rows'])
                )
            else:
                c['links'].append(link + ' · 本人决策依据：' + prior['reason'])
    if code in ('S2-A','S2-B','S2-C','S2-D','S4-A','D-01','D-04','S5-A','S5-B'):
        w = c['weeks']
        c['scope'] = (f"快照第 {w[0]['week']}–{w[-1]['week']} 周，共 {len(w)} 周。金额为小镇币、销量为杯、豆量为公斤。仅作本案比较，不回写上游订单。")
    if code in ('S5-A','S5-B'):
        c['links'].append('商圈研究员仅提交建议。管理处在沙盘执行并保留同基线对照，不改变正式市场税率、库存或资金。')
    return c


def validate(fields, choice):
    topics.require(set(choice) == {f['key'] for f in fields}, '请完整填写当前决策。')
    normalized = {}
    for f in fields:
        v = choice[f['key']]
        topics.require(f['min'] <= v <= f['max'] and isfinite(v), f"请检查{f['label']}的范围。")
        steps = (v - f['min']) / f['step']
        topics.require(abs(steps - round(steps)) < 1e-6, f"请检查{f['label']}的步长。")
        normalized[f['key']] = int(v) if f['step'] >= 1 else v
    return normalized


save = course.save


def outcome(db, owner, state):
    """只读对照；不能在封存后用已知实绩改判分数或重发奖励。"""
    if state.get('late'):
        return '封存时已有目标轮次结算，本次不计入预测误差。'
    if not state.get('targets'):
        return ''
    total = 0
    for number in state['targets']:
        entry = get_round_state(db, service.room_for(owner, 'solo'), number)
        if entry.get('status') != 'closed':
            return f'等待本人正式经营第 {number} 轮结算。'
        total += entry['state']['result']['revenue']

    def error(value):
        delta = abs(round(value * 100) - total)
        return f'{100*delta/total:.1f}%' if total else f'{delta/100:.2f} 小镇币（实绩为零，按绝对误差）'

    return (
        f"本人正式经营实绩：销售额合计 {total/100:.2f}。"
        f"我的预测误差 {error(state['choice']['forecast'])}，模型误差 {error(state['result']['model'])}。"
    )


def recipe(c):
    # 与在线调用共用唯一一份 Python 实现。只内嵌数字样本，不包含学号或用户填写的文字。
    from inspect import getsource
    sales = [r['sales'] for r in c['weeks']]
    return getsource(analysis_recipe) + f'\ncustomers = {c["customers"]!r}\nsales = {sales!r}\n'


def view(db, owner, room, code):
    row = get_round_state(db, room)
    c = row['state']['case']
    history = []
    for old in reversed(closed_rounds(db, room)):
        s = old['state']
        history.append(
            dict(
                number=old['round_no'],
                closed=old['closed_at'],
                source=s['case']['source'],
                outcome=outcome(db, owner, s),
                **{k:s[k] for k in ('course','run','verdict') if k in s},
                **{k: s.get(k) for k in ('choice', 'reason', 'review', 'result','hypothesis')},
                fields=s.get('fields') or topics.prepare(code, s['case'])['fields'],
                links=s['case'].get('links',[]), frozen=old['started_at'],
                **({'recipe':s['recipe']} if 'recipe' in s else {}),
            )
        )
    return dict(
        frozen=row['started_at'],
        **{k:row['state'][k] for k in ('course','run') if k in row['state']},
        **({'recipe': recipe(c)} if code=='D-01' and not row['state'].get('course') else {}),
        **topics.prepare(code, c),
        goal=topics.GOALS[code],
        number=row['round_no'],
        status=row['status'],
        source=c['source'], scope=c.get('scope',''),
        links=c['links'],
        wallet=service.wallet(db, owner),
        history=history,
    )


@router.post('/work/{code}')
def work(code: str, data: Work, request: Request):
    if code not in topics.GOALS:
        raise HTTPException(404, '未找到该实验。')
    with session(request, write=data.step != 'preview') as (db, owner, _):
        career.require(db, owner, request, code)
        room = service.room_for(owner, code)
        row = get_round_state(db, room)
        if data.step != 'open' and (not row or data.number != row['round_no']):
            raise HTTPException(409, '记录已更新，请刷新页面。')
        if (row.get('status') == 'open' and code.startswith('S3-')
                and row['state']['case'].get('borrower') != labs.NPC):
            if data.step != 'open':
                raise HTTPException(409, '原银行案卷仅供回顾，请重新进入岗位。')
            state = row['state']
            state['legacy_case'] = state['case']
            state['case'] = bank_case(db, owner, code)
            save(db, room, row['round_no'], state)
        path = course.resolve(db, owner, code, data, row)
        if data.step == 'next' or (data.step == 'open' and course.begin(db, row, path)):
            if row and not row['state'].get('review'):
                raise HTTPException(409, '请先归档修正建议。')
            issue_initial(db, owner)
            if data.dataset == 'same':
                if code != 'D-01' or data.step != 'next' or not row:
                    raise HTTPException(422, '只有重练分群委托时可沿用原资料。')
                c = row['state']['case']
                c['links'] = [link for link in c['links'] if not link.startswith('重用快照')]
                c['links'].append(f"重用快照 · D-01 第 {row['round_no']} 份，冻结于 {row['started_at']}。不更新原预测和实绩。")
            else:
                c = create_case(db, owner, code, row.get('round_no', 0) + 1, data.dataset, path)
            course.configure(c, code, path)
            open_round(db, room, state={'case': c, 'course': path})
        elif data.step == 'review':
            state = row['state']
            if row['status'] != 'closed' or state.get('review', data.reason) != data.reason:
                raise HTTPException(409, '不能改写该份复盘。')
            topics.require(len(data.reason) >= 4, '请写下修正计划。')
            if not state.get('review'):
                state['review'] = data.reason
                save(db, room, data.number, state)
        elif data.step in ('preview', 'seal', 'run'):
            s = row['state']
            if row['status'] == 'closed':
                if data.step != 'seal' or data.choice != s['choice'] or data.reason != s['reason'] or data.hypothesis!=s.get('hypothesis','') or data.verdict!=s.get('verdict'):
                    raise HTTPException(409, '本次决策已经封存。')
            else:
                fields = topics.prepare(code, s['case'])['fields']
                choice = validate(fields, data.choice)
                result = topics.evaluate(code, s['case'], choice)
                if data.step in ('preview', 'run'):
                    preview = {'estimate': result['estimate']}
                    if code == 'D-01':
                        preview['analysis'] = result['analysis']
                    if code == 'D-04' and s.get('run'):
                        preview['dashboard'] = result['comparison']
                    if data.step == 'run':
                        summary = result['estimate']
                        if code == 'D-04':
                            preview['dashboard'] = result['comparison']
                            labels = ('Pearson', 'Spearman')
                            summary = (f"{labels[choice['method']]} · {choice['window']} 周，"
                                       + '；'.join(f'{r[0]}与{r[1]} {r[2]}' for r in result['rows']))
                        else:
                            a = result['analysis']
                            summary += f" 基准 MAE {a['metrics'][0][1]}，保留 {a['kept']} 人，分 {choice['k']} 群。"
                        preview['run'] = course.record(db, row, code, data, choice, summary)
                    if code == 'S3-A' and not (choice['flow'] or choice['ratio'] != 1):
                        preview['estimate'] += ' 先手算原始现金流与覆盖倍数，再查看压力对照。'
                    elif result.get('evidence') and code not in ('S4-B','S5-B'):
                        preview['evidence']=result['evidence']
                    if code == 'S5-A':
                        preview['transmission'] = result['transmission']
                    if code in ('S5-A','S3-B','S2-C'):
                        preview['comparison'] = result['rows']
                    return preview
                topics.require(len(data.reason) >= 4, '请写下判断依据。')
                if targets := s['case'].get('targets'):
                    # 封存和检查在同一写事务里，即使两个标签页同时结算也不会拿事后预测算成绩。
                    first = get_round_state(db, service.room_for(owner, 'solo'), targets[0])
                    if first.get('status') == 'closed':
                        s['late'] = True
                    else:
                        s['targets'] = targets
                course.confirm(code, s, data, choice)
                if code=='D-01' and not s.get('course'):
                    s['recipe']=recipe(s['case'])
                s.update(fields=fields,choice=choice,result=result,reason=data.reason,hypothesis=data.hypothesis)
                settle_round(db, room, data.number, lambda *_: (s, []))
        return view(db, owner, room, code)


class ProgressRequest(Strict):
    """不接受学号、房间号或前端上报的分数。"""


def study_record(db, owner, code):
    room = service.room_for(owner, code)
    # 不将历史客群、价格表或原始单据搬到大厅；详情从各实验的封存档案查看。
    rows = db.execute("SELECT state FROM rounds WHERE room=? AND status='closed' ORDER BY round_no", (room,))
    first = revision = ''
    previous_course = None
    count = reward = reviews = 0
    for row in rows:
        state = json.loads(row['state'])
        count += 1
        reward += state.get('reward', 0)
        if count == 1 or previous_course != state.get('course'):
            first = state['decision']['reason'] if code in ('solo', 'trial') else state['reason']
            previous_course = state.get('course')
        revision = ''
        if review := state.get('review'):
            reviews += 1
            revision = review['note'] if isinstance(review, dict) else review
    if not count:
        return None
    if code in ('solo', 'trial'):
        final = 16 if code == 'solo' else 3
        status = 'review' if not state.get('review') else 'archived' if state['week'] == final else 'active'
        result = state['result']
        feedback = (
            f"第 {state['week']} 轮：预测 {state['decision']['forecast']} 杯，实际售出 {result['sold']} 杯。"
        )
        if 'review' in state:
            choice = state['review']['comparison']
            target = {'credit': '额度', 'beans': '订豆量', 'price': '售价'}[choice]
            difference = state['comparisons'][choice]['flow'] - result['flow']
            feedback += f'只改{target}，经营现金流变化 {difference/100:+.2f}。'
    elif code in topics.GOALS:
        passed = state['result']['passed']
        status = 'review' if not state.get('review') else 'passed' if passed else 'retry'
        feedback = state['result']['finding'] + outcome(db, owner, state)
    else:
        status = 'active' if state['week'] < 3 else 'passed' if state['qualified'] else 'retry'
        result, choice = state['result'], state['choice']
        if code == 'D-03':
            detail = f"比统一价营收变化 {result['revenue']-result['baseline']:+}，转店 {result['lost']} 人。"
        elif code == 'E-02':
            detail = f"挂牌 {choice['quote']}，结存 {result['next']['stock']} kg，违约赔付 {result['penalty']}。"
        elif code == 'E-03':
            detail = f"手算覆盖 {choice['ratio']}，核对为 {result['ratio']}，签批 {choice['credit']}、规则额度 {result['standard']}。"
        else:
            detail = f"报价 {choice['price']}，售出 {result['sales'][0]} 杯，固定价对照 {result['baseline']} 杯。"
        feedback = detail + f"第 {state['week']} 轮：本轮{'达标' if state['result']['passed'] else '需复核'}。每组三轮至少两轮达标。"
    # 新建空白重练由 resume 指向，不改变上一份已封存记录的认定。
    if code not in topics.GOALS and get_round_state(db, room).get('status') == 'open':
        status = 'active'
    return dict(
        **course.evidence(state),
        evidence_no=count, at=state.get('case', {}).get('source') or ('正式门店' if code=='solo' else '实训副本'),
        count=count,
        reviews=reviews,
        status=status,
        method=topics.GOALS.get(code, {
            'trial':'用同一期开局做单变量对照','solo':'核对订单、收款、借还和期末余量',
            'E-02':'成本与履约率','E-03':'按实付现金流核定额度','E-04':'价格、份额与产能',
            'D-03':'单一价格对照、流失与公平约束'}.get(code,'')),
        decision=(state.get('decision',{}).get('reason') or state.get('reason','')),
        hypothesis=state.get('hypothesis',''),
        first=first,
        revision=revision,
        feedback=feedback,
        reward=reward,
    )


@router.post('/progress')
def progress(data: ProgressRequest, request: Request):
    with session(request) as (db, owner, _):
        issue_initial(db, owner)
    with session(request, write=False) as (db, owner, _):
        records, resume = {}, {}
        for code in ('solo', 'trial', 'E-02', 'E-03', 'E-04', 'D-03', *topics.GOALS):
            opened = db.execute("SELECT started_at FROM rounds WHERE room=? AND status='open' ORDER BY round_no DESC LIMIT 1",
                                (service.room_for(owner, code),)).fetchone()
            if opened and code != 'solo':
                resume[code] = opened[0]
            record = study_record(db, owner, code)
            if record:
                records[code] = record
        return dict(wallet=service.wallet(db, owner), records=records, resume=resume, profiles=career.profiles(db, owner), course=course.current(db,owner))


def attachments(db, owner, records):
    """随快照封存数据附件，报告不用重新取当前上游版本。"""
    files = {}
    for code in records:
        state = latest(db, owner, code)
        result = state['result']
        if code == 'D-01':
            audit = result['analysis']
            files[code] = [audit['audit'], audit['clusters'], audit['metrics']]
            if audit.get('campaign'):
                files['campaign'] = audit['campaign']
        elif code == 'D-03':
            rows = closed_rounds(db, service.room_for(owner, code))[-state['week']:]
            files[code] = [[r['state']['week'], r['state']['result']['baseline'],
                            r['state']['result']['revenue'], r['state']['result']['lost']] for r in rows]
        else:
            files[code] = [result['rows'], state['choice']['forecast'], result['model']]
    return files


class Delivery(Strict):
    track: Literal['cafe','bank','supply','competition','digital']
    version: int = Field(default=0, ge=0)
    conclusions: list[str] = Field(default_factory=list, max_length=3)
    references: dict[str, int] = Field(default_factory=dict, max_length=6)


@router.post('/delivery')
def deliver(data: Delivery, request: Request):
    with session(request, write=bool(data.conclusions)) as (db,owner,_):
        room=service.room_for(owner,'delivery-'+data.track)
        codes=career.TRACKS[data.track][1]
        if data.track=='cafe':
            codes=(*codes,'solo')
        current=get_round_state(db,room)
        if data.conclusions:
            if len(data.conclusions)!=3 or any(not 4<=len(s.strip())<=500 for s in data.conclusions):
                raise HTTPException(422,'请分别写明三项交付内容，每项 4–500 字。')
            if current.get('round_no',0)!=data.version:
                raise HTTPException(409,'报告已有新版本，请刷新后查看。')
            records={code:r for code in codes if (r:=study_record(db,owner,code))}
            active = course.current(db, owner) if data.track == 'digital' else None
            if active:
                records = {k:v for k,v in records.items() if v.get('course') == active}
            if not records or {code:r['count'] for code,r in records.items()}!=data.references:
                raise HTTPException(409,'请核对最新封存记录后再交付。')
            row=open_round(db,room)
            result=dict(records=records,conclusions=data.conclusions)
            if active:
                result.update(course=active, complete=len(records)==3 and
                              all(r['status'] in ('passed','retry') for r in records.values()))
                result['attachments'] = attachments(db, owner, records)
            settle_round(db,room,row['round_no'],lambda *_:(result,[]))
        return [dict(number=r['round_no'],closed=r['closed_at'],**r['state']) for r in reversed(closed_rounds(db,room))]
