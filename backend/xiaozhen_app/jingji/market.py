"""E-01 单店教学局。货币以分、豆以克计；预览/重放与封轮共用同一计算。"""
from __future__ import annotations
from math import ceil

from .npc_econ import laogu_next_price

GRAMS = 20
FRESH = 500
DEBT = 170_000
# 基准局两班；每增减一班，周产能和固定支出一起变动。
SHIFTS = {1: (800, 920_000), 2: (1000, 1_000_000), 3: (1200, 1_080_000)}


def initial() -> dict:
    return dict(cash=220_000, credit=500_000, price=5000, stock=0, book=0,
                arrears=0, supply=60_000, replacement=4000)


def allocate(orders: list[int], supply: int, turn: int) -> list[int]:
    """按有效订量配给，最大余数法分完最后几克；并列顺序轮转。"""
    total = sum(orders)
    if total <= supply:
        return orders.copy()
    fills = [q * supply // total for q in orders]
    priority = sorted(range(len(orders)), key=lambda i: (
        -(orders[i] * supply % total), (i - turn) % len(orders)))
    for i in priority[:supply - sum(fills)]:
        fills[i] += 1
    return fills


def _beans_cost(grams: int, price: int) -> int:
    return (grams * price + 500) // 1000


def credit_for(flow: int, due: int) -> int:
    # 用未取整的比率分档，避免 1.099 显示为 1.10 后误批。
    for percent, credit in [(110, 500_000), (100, 300_000), (80, 180_000)]:
        if flow * 100 >= due * percent:
            return credit
    return 100_000


def affordable(opening: dict, limit: int, deferred=False) -> int:
    funds = opening['cash'] + opening['credit']
    lo, hi = 0, limit
    while lo < hi:
        mid = (lo + hi + 1) // 2
        grams = max(0, mid * GRAMS - opening['stock'])
        total = _beans_cost(grams, opening['price'])
        if total - (total//2 if deferred else 0) + mid * FRESH <= funds:
            lo = mid
        else:
            hi = mid - 1
    return lo


def preview(opening: dict, plan: dict) -> dict:
    """先保成套原料；有余款才按计划追加库存，不把超预算意向计入市场。"""
    funds = opening['cash'] + opening['credit']
    capacity, fixed = SHIFTS[plan['shifts']]
    beans, fresh, price = plan['beans'], plan['fresh'], opening['price']
    target = min((beans + opening['stock']) // GRAMS, fresh)
    deferred = bool(plan.get('deferred'))
    limit = affordable(opening, 1500, deferred)
    if target > limit:
        fresh, beans = limit, max(0, limit * GRAMS - opening['stock'])
    else:
        max_grams = ((funds - target * FRESH) * (2 if deferred else 1) * 1000 + 499) // price
        beans = min(beans, max_grams)
        quote = _beans_cost(beans, price)
        fresh = min(fresh, (funds - quote + (quote//2 if deferred else 0)) // FRESH)
    quote = _beans_cost(beans, price)
    cost = quote + fresh * FRESH - (quote//2 if deferred else 0)
    return dict(funds=funds, limit=limit, capacity=capacity, fixed=fixed, beans=beans,
                fresh=fresh, cost=cost, target=target, ready=min(limit, target, capacity),
                advance=max(0, cost - opening['cash']))


def compute(opening: dict, plan: dict, week: int) -> dict:
    p = preview(opening, plan)
    # 两家同行合计：30 - 0.5 × (挂牌价 - 50) 公斤，首轮团购另加 10 公斤。
    price = opening['price']
    peers = max(0, 30_000 - 5 * (price - 5000)) + (10_000 if week == 1 else 0)
    allocated, peer_filled = allocate([p['beans'], peers], opening['supply'], week - 1)
    remaining = opening['supply'] - allocated - peer_filled
    unfilled = p['beans'] + peers - allocated - peer_filled
    quote = laogu_next_price(price / 100, opening['replacement'] / 100, remaining / 1000, unfilled / 1000)
    demand = round(1000 * (plan['price'] / 18) ** -1.5)
    stock = opening['stock'] + allocated
    sold = demand
    lost = {}
    # 同一顾客只记一次。钱不够与主动少订、供应商配给、班次不足分开。
    for key, ceiling in [('beans', (opening['stock'] + plan['beans']) // GRAMS),
                         ('fresh', plan['fresh']), ('funds', p['limit']),
                         ('supply', stock // GRAMS), ('capacity', p['capacity'])]:
        lost[key] = max(0, sold - ceiling)
        sold -= lost[key]
    revenue = sold * plan['price'] * 100
    beans_cost = _beans_cost(allocated, price)
    fresh_cost = p['fresh'] * FRESH
    # 老顾只对实收豆款赊一半，鲜料现付。分币余数当期付；未交付部分既不入库也不挂账。
    payable = beans_cost // 2 if plan.get('deferred') else 0
    cost = beans_cost + fresh_cost - payable
    advance = max(0, cost - opening['cash'])
    available = opening['cash'] + advance - cost + revenue
    # 资金不足不虚构已付款。未付租薪与周转、本息一起结转，不能靠卸任清零。
    paid_fixed = min(p['fixed'], available)
    available -= paid_fixed
    repaid = min(advance, available)
    available -= repaid
    principal, interest = opening.get('principal', 0), opening.get('interest', 0)
    supplier_due = opening.get('payable', 0)
    due = DEBT + opening['arrears'] + principal + interest + supplier_due
    paid = min(due, available)
    arrears = due - paid + advance - repaid + p['fixed'] - paid_fixed
    flow = revenue - cost - paid_fixed
    closing_stock = stock - sold * GRAMS
    book = opening['book'] + beans_cost
    closing_book = (book * closing_stock + stock // 2) // stock if stock else 0
    profit = revenue - fresh_cost - (book - closing_book) - p['fixed'] - interest
    following = dict(opening, cash=available - paid, credit=credit_for(flow, due),
                     price=round(quote * 100), stock=closing_stock, book=closing_book, arrears=arrears)
    # 旧应付优先偿还，未付的部分作为逾期货款保留债权人，不能重复滚入一般欠款。
    supplier_paid = min(paid, supplier_due)
    carried = supplier_due - supplier_paid
    following['arrears'] -= carried
    following.pop('payable', None)
    if payable + carried:
        following['payable'] = payable + carried
    if carried:
        following['overdue'] = carried
    else:
        following.pop('overdue', None)
    following.pop('principal', None)
    following.pop('interest', None)
    return {**p, 'payable':payable, 'supplier_paid':supplier_paid, 'principal': principal, 'interest': interest, 'peers': peers, 'peer_filled': peer_filled, 'remaining': remaining,
            'unfilled': unfilled, 'allocated': allocated, 'demand': demand, 'sold': sold,
            'lost': lost, 'revenue': revenue, 'cost': cost, 'beans_cost': beans_cost,
            'fresh_cost': fresh_cost, 'advance': advance, 'paid_fixed': paid_fixed,
            'repaid': repaid, 'due': due, 'paid': paid, 'flow': flow, 'profit': profit,
            'coverage': round(flow / due, 4), 'next': following}


def comparisons(opening: dict, plan: dict, week: int) -> dict:
    """只改一个输入，不写入分录；对照也从当时的期初状态重放。"""
    cases = {
        'credit': (dict(opening, credit=500_000 if opening['credit'] != 500_000 else 300_000), plan),
        'price': (opening, dict(plan, price=plan['price'] + (1 if plan['price'] < 24 else -1))),
        'beans': (opening, dict(plan, beans=plan['beans'] + (-5000 if plan['beans'] >= 5000 else 5000))),
    }
    out = {}
    for key, (start, choice) in cases.items():
        r = compute(start, choice, week)
        out[key] = dict(value=start['credit'] if key == 'credit' else choice[key],
                        sold=r['sold'], flow=r['flow'], quote=r['next']['price'], credit=r['next']['credit'])
    return out


def receipts(room: str, opening: dict, result: dict) -> list[dict]:
    """企业账户只按分记账；个人货币使用独立账户，不把营业额当个人奖励。"""
    shop = f'shop:{room}'
    def transfer(source, target, value, memo, ref):
        return dict(debit=source, credit=target, amount=value, scene='E-01', memo=memo, ref=ref)
    items = [
        transfer(f'bank:{room}', shop, result['advance'], '周转垫款', 'bank'),
        transfer(shop, f'laogu:{room}', result['beans_cost'] - result.get('payable', 0), '咖啡豆采购现付', 'order'),
        transfer(shop, f'fresh:{room}', result['fresh_cost'], '鲜料采购', 'order'),
        transfer(f'customers:{room}', shop, result['revenue'], '售出咖啡', 'sales'),
        transfer(shop, f'fixed:{room}', result['paid_fixed'], '租金与工资', 'sales'),
        transfer(shop, f'bank:{room}', result['repaid'], '归还周转款', 'bank'),
        transfer(shop, f'laogu:{room}', result.get('supplier_paid', 0), '偿还应付豆款', 'order'),
        transfer(shop, f'bank:{room}', result['paid'] - result.get('supplier_paid',0), '支付到期款', 'bank'),
    ]
    delta = sum(i['amount'] * (1 if i['credit'] == shop else -1) for i in items)
    if opening['cash'] + delta != result['next']['cash']:
        raise ValueError('现金与分录不平')
    return [i for i in items if i['amount']]


def scenarios(opening, plan, week):
    """不写账。固定同一周供给、债务、订量和班次，只改变菜单价。"""
    rows = []
    for price in range(14, 25):
        r = compute(opening, dict(plan, price=price), week)
        unit = price * 100 - FRESH - opening['price'] * GRAMS / 1000
        rows.append(dict(material=min((opening['stock']+r['allocated'])//GRAMS,r['fresh']), price=price, demand=r['demand'], sold=r['sold'], profit=r['profit'],
                         contribution=round(unit), breakeven=ceil(r['fixed'] / unit),
                         revenue=r['revenue'], cost=r['cost'], due=r['due'], coverage=r['coverage'],
                         flow=r['flow'], cash=r['next']['cash'], credit=r['next']['credit']))
    return rows


def bottlenecks():
    """迁移实验使用统一充足供给，不把首周同行的配给混入产能效应。"""
    rows = []
    start = dict(initial(), supply=90000)
    for name, quantity, shifts in [('原方案',1000,2), ('只备料',1100,2), ('只增班',1000,3), ('两者都增',1100,3)]:
        for price in (18, 17):
            plan = dict(price=price, beans=quantity * GRAMS, fresh=quantity, shifts=shifts)
            r = compute(start, plan, 1)
            rows.append([name, price, r['sold'], r['profit']/100, r['next']['cash']/100])
    return rows
