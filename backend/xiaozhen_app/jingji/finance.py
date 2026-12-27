"""个人储蓄用整枚小镇币；经营贷用分，与个人账、实训案卷完全隔离。"""
import json
from fastapi import HTTPException

from .market import DEBT, SHIFTS
from .round import balance, get_round_state, transfer


def personal(db, owner, current, data, wallet):
    if wallet['version'] != data.version:
        raise HTTPException(409, '个人账户已有新流水，请刷新后核对。')
    if data.action == 'badge':
        if data.amount != 50 or wallet['badge'] or wallet['balance'] < 50:
            raise HTTPException(409, '请核对纪念章价格、余额和持有状态。')
        transfer(db, current['room'], current['round_no'], current['date_end'], 121,
                 debit=owner, credit='npc:zhoubo', amount=50, scene='badge', memo='购买港湾鱼获纪念章（个人装饰）')
        return
    deposit = data.action == 'deposit'
    if data.amount > wallet['balance' if deposit else 'savings']:
        raise HTTPException(409, '可用余额不足。')
    src, dest = owner, 'savings:' + owner
    if not deposit:
        src, dest = dest, src
    transfer(db, current['room'], current['round_no'], current['date_end'], 120,
             debit=src, credit=dest, amount=data.amount, scene=data.action,
             memo='存入个人活期' if deposit else '从活期转回钱包')


def payroll(db, owner, current, result):
    # 工资已包含在付出的固定费用中；从代发池分配，不再扣一次门店现金。
    n = current['round_no']
    wage = min(30, result['paid_fixed'] // 100)
    savings = 'savings:' + owner
    interest = balance(db, savings) // 100
    for seq, (payer, payee, amount, scene, memo) in enumerate([
        ('payroll', owner, wage, 'salary', f'栖木咖啡 · 第 {n} 周店长工资（已含在租薪中）'),
        ('npc:heming', savings, interest, 'interest', f'第 {n} 周个人存款利息转存'),
    ], 110):
        if amount:
            transfer(db, current['room'], n, current['date_end'], seq, debit=payer, credit=payee,
                     amount=amount, scene=scene, memo=memo, ref=f'{scene}-{n}')
    return dict(salary=wage, interest=interest)


def loan(db, current, step, amount, receipts=None, purchases=None):
    """每周一份经营贷。以已归档的上周流水审查，只有提款动作产生经营分录。"""
    state, n, room = current['state'], current['round_no'], current['room']
    if current['status'] != 'open':
        raise HTTPException(409, '本周已经封账。')
    opening = state['opening']
    form = state.get('loan', {})
    status = form.get('status')
    if step == form.get('last') and (step != 'apply' or form['requested'] == amount * 100):
        if step == 'supplement' and (form['receipts'], form['purchases']) != (receipts*100, purchases*100):
            raise HTTPException(409, '本次补件已提交，不可替换已递交的预算。')
        return
    if step == 'apply' and not status:
        if n < 2:
            raise HTTPException(409, '请先完成第一周正式经营与复盘，备齐流水。')
        last = get_round_state(db, room, n-1)['state']['result']
        form.update(requested=amount * 100, status='pending', flow=last['flow'], due=last['due'],
                    message=f'已附第 {n-1} 周正式经营流水。请提交何明远审查。')
    elif step == 'audit' and status == 'pending' and form['requested'] > 300000 and 'budget' not in form:
        form.update(status='missing', message='何明远：大额申请须补交本周现金预算。请按两班租薪口径预计回款与采购付款，预算不生成订单。')
    elif step == 'supplement' and status == 'missing':
        # 经营贷当周借还本金额相抵；先看可用于付息的净余量，再受上周流水对应的额度约束。
        budget = opening['cash'] + receipts*100 - purchases*100 - SHIFTS[2][1] - DEBT - opening['arrears'] - opening.get('payable', 0)
        form.update(status='pending', receipts=receipts*100, purchases=purchases*100, budget=budget,
                    message=f'补件已收。两班、当周还本时付息前预计余款 {budget/100:.2f}，请重新提交审查。')
    elif step == 'audit' and status == 'pending':
        flow, due = form['flow'], form['due']
        # 经营贷独立于每周免息垫款；当期存在欠付或现金流覆盖不足，不追加敞口。
        ceiling = 0 if opening['arrears'] or opening.get('overdue') or flow < due else 300000 if flow*10 >= due*11 else 100000
        # 利息须有预算覆盖，金额向下取整至百元。高报预算不能突破历史流水的上限。
        maximum = min(ceiling, form['requested'])
        approved = min(maximum, max(0, form['budget']//100)*10000) if 'budget' in form else maximum
        if approved < maximum:
            verdict = ('减额批准' if approved else '拒绝') + '：预算中可用于付息的余款不足'
        elif not approved:
            verdict = '拒绝：存在欠付或覆盖不足 1 倍，请压缩采购'
        else:
            verdict = '减额批准：受覆盖分档上限约束' if approved < form['requested'] else '批准：请核对合同'
        form.update(status='approved' if approved else 'rejected', approved=approved, interest=approved//100,
                    message=f'何明远：上周覆盖 {flow/due:.3f} 倍，欠付 {opening["arrears"]/100:g}。{verdict}。')
    elif step == 'sign' and status == 'approved':
        form.update(status='signed', message='已签约。提款前没有借款，也不计息；未提款的承诺本周封账后失效。')
    elif step == 'draw' and status == 'signed':
        principal = form['approved']
        opening.update(cash=opening['cash']+principal, principal=principal, interest=form['interest'])
        transfer(db, room, n, current['date_start'], 90, debit='bank:'+room, credit='shop:'+room,
                 amount=principal, scene='loan', ref=f'loan-{n}', memo='经营贷实际到账')
        form.update(status='funded', message=f'经营贷已到账，凭证 loan-{n}。本周末自动还本付息，不足部分转入欠款。')
    else:
        raise HTTPException(409, '经营贷状态已更新或不符合办理条件，请重新核对。')
    form.update(revision=form.get('revision',0)+1, last=step)
    state['loan'] = form
    db.execute('UPDATE rounds SET state=? WHERE room=? AND round_no=?',
               (json.dumps(state, ensure_ascii=False), room, n))
