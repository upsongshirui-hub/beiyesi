"""单人经营场次。所有写入（含工资、任期）与相应回执在同一数据库事务里。"""
from __future__ import annotations

import json
import random

from fastapi import HTTPException

from . import finance, market, npc_econ
from .round import (balance, closed_rounds, get_round_state, issue_initial, now,
                    open_round, settle_round, transfer, wallet_entries)


def term(conn, owner):
    row = conn.execute('SELECT * FROM role_records WHERE owner=? AND ended_at IS NULL', (owner,)).fetchone()
    return _public_term(row) if row else None


def _public_term(row):
    return {k: row[k] for k in row.keys() if k not in ('owner', 'id')}


def wallet(conn, owner):
    active = term(conn, owner)
    saving = 'savings:' + owner
    version = conn.execute('SELECT COALESCE(MAX(id),0) FROM entries WHERE debit IN (?,?) OR credit IN (?,?)',
                           (owner, saving, owner, saving)).fetchone()[0]
    badge = bool(conn.execute("SELECT 1 FROM entries WHERE debit=? AND scene='badge' LIMIT 1", (owner,)).fetchone())
    return dict(badge=badge, version=version, savings=balance(conn, saving), savings_entries=wallet_entries(conn, saving),
                role=active['role'] if active else None, balance=balance(conn, owner),
                entries=wallet_entries(conn, owner), experience=balance(conn, f'xp:{owner}'))


def change_role(conn, owner, role):
    active = term(conn, owner)
    if role and not active:
        conn.execute('INSERT INTO role_records(owner,role,started_at) VALUES(?,?,?)', (owner, role, now()))
    elif not role and active:
        conn.execute('UPDATE role_records SET ended_at=? WHERE owner=? AND ended_at IS NULL', (now(), owner))


def pay_fish(conn, owner, amount, current, memo):
    transfer(conn, current['room'], current['round_no'], current['date_end'], 100,
             debit='npc:zhoubo', credit=owner, amount=amount, scene='fish', memo=memo)
    return amount


def _opening(room, number, week, clock, previous=None):
    """房间级快照，绝不把某个学生的价格/信用写回全镇共享 NPC 或广播。"""
    rng = random.Random(f'{room}:{number}')
    market_state = market.initial()
    goods, bank = {}, {}
    if previous:
        r = previous['result']
        market_state = r['next']
        goods = dict(price=previous['opening']['price'] / 100, end_stock=r['remaining'] / 1000,
                     unsatisfied_orders=r['unfilled'] / 1000, restock_cost=market_state['replacement'] / 100,
                     avail=market_state['supply'] / 1000)
        last = previous['npcs']['heming']
        bank = dict(last, npl_rate=int(market_state['arrears'] > 0),
                    consecutive_profit=last['consecutive_profit'] + 1 if r['profit'] > 0 else 0)
    npcs = dict(laogu=npc_econ.update_laogu({}, goods, number, rng),
                heming=npc_econ.update_heming({}, bank, number),
                zhoubo=npc_econ.update_zhoubo({}, number, clock['weather'], clock['season'], rng))
    # 只看当前学生、本局已经封存的有效订量（克）。备货提示不改写挂牌公式与可售量。
    orders = []
    if previous:
        history = previous['npcs']['laogu'].get('order_history', [])
        orders = (history + [r['beans'] + r['peers']])[-8:]
    supplier = npcs['laogu']
    supplier['order_history'] = orders
    if orders:
        forecast = round(sum(orders) / len(orders))
        target = forecast + int(npc_econ.TARGET_STOCK * 1000)
        supplier.update(forecast=forecast, stock_target=target)
        supplier['advice'] = (f'近 {len(orders)} 轮平均订量 {forecast / 1000:g} 公斤，'
                              f'加上安全库存，目标备货 {target / 1000:g} 公斤。'
                              + ('现货低于目标，留意配给。' if target > market_state['supply'] else '现货达到目标。'))
    npcs['heming']['consecutive_profit'] = bank.get('consecutive_profit', 0)
    npcs['heming']['credit'] = market_state['credit'] / 100
    return dict(opening=market_state, week=week, npcs=npcs)


def start(conn, owner, mode, clock):
    room = room_for(owner, mode)
    current = get_round_state(conn, room)
    if not current:
        issue_initial(conn, owner)
        current = open_round(conn, room, {'total_rounds': 3 if mode == 'trial' else 16},
                             state=_opening(room, 1, 1, clock))
    return current


def room_for(owner, mode):
    return f'{mode}:{owner}'


def latest(db, owner, code):
    """只引用本人已封存的上游决策，跳过未提交的草稿。"""
    room = room_for(owner, code)
    r = get_round_state(db, room)
    if r and r['status'] == 'open':
        r = get_round_state(db, room, r['round_no'] - 1)
    return {**r['state'], '_reference': f"{code} 第 {r['round_no']} 份 · {r['closed_at']}"} if r else {}


def public_round(row):
    return {k: v for k, v in row.items() if k != 'room'}


def view(conn, owner, mode, species, *, compact=False):
    room = room_for(owner, mode)
    current = get_round_state(conn, room)
    npcs = current['state']['npcs']
    quotes = {**npcs, 'zhoubo': npc_econ.fish_board(npcs['zhoubo'], species)}
    sold = conn.execute("SELECT 1 FROM entries WHERE room=? AND round_no=? AND scene='fish'",
                        (room, current['round_no'])).fetchone()
    if compact:
        # 地图只取本轮报价、风险标记和钱包，避免每次关闭实验都传送整个经营档案。
        opening = current['state']['opening']
        return dict(current={'round_no': current['round_no'], 'total_rounds': current['config']['total_rounds']},
                    market={k: opening[k] for k in ('arrears', 'credit')},
                    npcs={'laogu': {'price': npcs['laogu']['price']}, 'zhoubo': quotes['zhoubo']},
                    fish_sold=bool(sold), wallet=wallet(conn, owner))
    history = [public_round(r) for r in closed_rounds(conn, room)]
    terms = conn.execute('SELECT * FROM role_records WHERE owner=? AND ended_at IS NOT NULL ORDER BY id DESC', (owner,))
    report = None
    if mode == 'solo' and current['status']=='open':
        row = get_round_state(conn,room_for(owner,'D-01'))
        if row.get('status') == 'open':
            row = get_round_state(conn,room_for(owner,'D-01'), row['round_no']-1)
        record = row.get('state',{})
        if record.get('targets') == [current['round_no']]:
            report = dict(number=row['round_no'], source=record['case']['source'], closed=row['closed_at'],
                          forecast=record['choice']['forecast'], note=record.get('review') or record['reason'])
    return dict(mode=mode, current=public_round(current), history=history, report=report,
                market=current['state']['opening'], npcs=quotes, fish_sold=bool(sold),
                wallet=wallet(conn, owner), term=term(conn, owner), term_history=[_public_term(t) for t in terms])


def require_round(conn, owner, mode, number):
    current = get_round_state(conn, room_for(owner, mode))
    if not current or current['round_no'] != number:
        raise HTTPException(409, '本轮已更新，请刷新后查看最新回执。')
    return current


def check_contract(mode, current, plan):
    if not plan.get('deferred'):
        return
    o = current['state']['opening']
    if mode != 'solo' or not 1 < current['round_no'] < 16 or o['arrears'] or o.get('overdue'):
        raise HTTPException(409, '老顾只向无欠付的正式门店开放第 2 至 15 周账期。')


def seal(conn, owner, mode, number, decision, loan_revision=0):
    current = require_round(conn, owner, mode, number)
    if current['status'] == 'closed':
        if current['state']['decision'] != decision:
            raise HTTPException(409, '本轮已封存，不能修改订单。')
        return
    if current['state'].get('loan', {}).get('revision', 0) != loan_revision:
        raise HTTPException(409, '银行业务已更新，请同步门店资金后再确认订单。')
    check_contract(mode, current, decision)
    if mode == 'solo' and not term(conn, owner):
        raise HTTPException(403, '正式经营需要先上任店长，也可以去实验大厅试玩。')
    room = current['room']
    reference = None
    if report_no := decision.get('report_no'):
        source = get_round_state(conn, room_for(owner, 'D-01'), report_no)
        report = source.get('state', {})
        if mode != 'solo' or source.get('status') != 'closed' or report.get('targets') != [number]:
            raise HTTPException(409, '仅可引用本周对应的本人封存预测，请重新核对。')
        forecast = report['choice']['forecast']
        cups = min(1500, (2*forecast + decision['price']) // (2*decision['price']))
        if decision['forecast'] != cups:
            raise HTTPException(409, '引用的预计销量与售价不符，请按新售价重新引用或自行估计。')
        reference = dict(number=report_no, closed=source['closed_at'], source=report['case']['source'],
                         forecast=forecast, cups=cups, price=decision['price'])

    def calculate(state, config):
        opening, week = state['opening'], state['week']
        if reference:
            state['reference'] = reference
        result = market.compute(opening, decision, week)
        entries = market.receipts(room, opening, result)
        # 试玩也保留单据供复盘，但不进正式市场账本。
        state.update(decision=decision, result=result,
                     comparisons=market.comparisons(opening, decision, week),
                     receipts=[dict(ref=e['ref'], memo=e['memo'], amount=e['amount'] if e['credit'] == f'shop:{room}'
                                    else -e['amount']) for e in entries])
        if mode == 'trial':
            return state, []
        state['payroll'] = finance.payroll(conn, owner, current, result)
        if 'loan' in state:
            loan = state['loan']
            if loan['status'] == 'funded':
                state['receipts'].insert(0, dict(ref=f'loan-{number}', memo='经营贷实际到账', amount=result['principal']))
                loan['status'] = 'arrears' if result['paid'] < result['due'] else 'repaid'
            elif loan['status'] != 'rejected':
                loan['status'] = 'expired'
        if number == 1:
            entries.insert(0, dict(debit='capital:' + room, credit='shop:' + room,
                                   amount=opening['cash'], scene='E-01', ref='capital', memo='期初现金'))
        conn.execute('UPDATE role_records SET decisions=decisions+1, revenue=revenue+?, profit=profit+?, '
                     'defaults=defaults+? WHERE owner=? AND ended_at IS NULL',
                     (result['revenue'], result['profit'], int(bool(result['next']['arrears'] or result['next'].get('overdue'))), owner))
        return state, entries

    settle_round(conn, room, number, calculate)


def review(conn, owner, mode, number, data, clock):
    room = room_for(owner, mode)
    current = get_round_state(conn, room, number)
    if not current or current['status'] != 'closed':
        raise HTTPException(409, '请先提交本轮决策。')
    state = current['state']
    if 'review' in state:
        if state['review'] != data:
            raise HTTPException(409, '复盘已归档，不能重复改写。')
        return
    state['review'] = data
    week = state['week']
    conn.execute('UPDATE rounds SET state=? WHERE room=? AND round_no=?',
                 (json.dumps(state, ensure_ascii=False), room, number))
    if week < current['config']['total_rounds']:
        open_round(conn, room, state=_opening(room, number + 1, week + 1, clock, state))


def retry_trial(conn, owner, number, clock):
    current = require_round(conn, owner, 'trial', number)
    state = current['state']
    if state['week'] != 3 or 'review' not in state:
        raise HTTPException(409, '请先完成三轮复盘。')
    room = current['room']
    open_round(conn, room, state=_opening(room, number + 1, 1, clock))
