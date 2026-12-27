"""三章共享同一份委托。重练新开编号，旧的计算、预测与报告只读。"""
from inspect import getsource
import json
from typing import Literal

from fastapi import HTTPException

from . import analysis_recipe as recipe, service
from .round import get_round_state, now

Depth = Literal['basic', 'professional', 'python']
Verdict = Literal['支持', '推翻', '证据不足']
CHAPTERS = ('D-01', 'D-03', 'D-04')


def current(db, owner):
    # 允许从任意一章入职。首次完整委托后，以首章编号作为后续重练的版本号。
    for code in CHAPTERS:
        row = get_round_state(db, service.room_for(owner, code))
        if course := row.get('state', {}).get('course'):
            return course
    return None


def resolve(db, owner, code, data, row):
    if code not in CHAPTERS:
        if data.depth or data.step == 'run':
            raise HTTPException(422, '只有分析师委托可使用分析模式。')
        return None
    course = current(db, owner)
    if code == 'D-01' and data.step == 'next' and (course or data.depth):
        for other in CHAPTERS[1:]:
            last = get_round_state(db, service.room_for(owner, other))
            if last and (last['status'] == 'open' or not (
                last['state'].get('review') or last['state'].get('week') == 3
            )):
                raise HTTPException(409, f'请先完成 {other} 的本次任务，避免丢失在做的委托。')
        return {'depth': data.depth or course['depth'], 'cycle': row['round_no'] + 1}
    if course and data.depth and course['depth'] != data.depth:
        raise HTTPException(409, '这份委托已选择其他模式，请重新进入。要换模式，请复盘后重练第一章。')
    if not course and data.depth and data.step == 'open':
        course = {'depth': data.depth, 'cycle': 1}
    if data.step == 'run' and (not course or course['depth']=='basic' or not row.get('state',{}).get('course')):
        raise HTTPException(409, '请先确认分析深度。')
    if data.step != 'open' and row.get('state', {}).get('course') not in (None, course):
        raise HTTPException(409, '已开始新委托，请重新进入。')
    return course


def save(db, room, number, state):
    db.execute('UPDATE rounds SET state=? WHERE room=? AND round_no=?',
               (json.dumps(state, ensure_ascii=False), room, number))


def configure(case, code, course):
    if not course:
        return
    if code == 'D-04':
        case.update(comparison=course['depth']!='basic', dashboard=True)
    if code == 'D-01':
        case.update(campaign=True, basic=course['depth']=='basic')


def begin(db, row, course):
    """只有已结束的委托才能换批。旧版未完成的案例就地保留基线，绝不改写旧结论。"""
    if not row:
        return True
    if not course:
        return False
    state = row['state']
    if row['status'] == 'open' and not state.get('course'):
        state['course'] = course
        configure(state['case'], row['room'].split(':')[0], course)
        save(db, row['room'], row['round_no'], state)
    # 新版首章重练后，原版已结的下游档案也只能作为历史查看，不能充当这一批的结果。
    return (row['status'] == 'closed' and state.get('course') != course and
            bool(state.get('course') or (course['cycle']>1 and not row['room'].startswith('D-01:'))))


def source(code, case, params):
    """只生成已校验的数值输入和本站固定函数；不把学号、自由文本或学生源码拼进程序。"""
    if code == 'D-01':
        funcs = [recipe.segments, recipe.forecasts, recipe.campaign, recipe.run]
        inputs = {'customers': case['customers'], 'sales': [w['sales'] for w in case['weeks']]}
        call = 'run(customers, sales[-window:], k, alpha, model, clean, frequency, value, basket, design, coupon)'
    elif code == 'D-03':
        funcs = [recipe.price_test]
        inputs = {'heat': case['heat'], 'sensitive': case.get('sensitive')}
        call = 'price_test(heat, sensitive, prices, stress)'
    else:
        funcs = [recipe.dashboard]
        fields = ['week', 'price', 'sold', 'beans', 'profit', 'flow', 'credit', 'sales']
        inputs = {'weeks': [[w[k] for k in fields] for w in case['weeks']]}
        call = 'dashboard(weeks, [m0, m1, m2], window, method)'
    body = '\n'.join(getsource(fn) for fn in funcs)
    values = '\n'.join(f'{key} = {value!r}' for key, value in {**inputs, **params}.items())
    return ('# 小镇商业分析 · Python 3.10+ · 仅使用标准库\n'
            'from statistics import fmean, median, pstdev, correlation\nfrom math import sqrt\n\n'
            f'{body}\n{values}\nresult = {call}\nprint(result)\n')


def parameters(code, state, choice, stress=50):
    if code == 'D-03':
        case = state['case']
        return dict(prices=[[choice['prices'][s+'|'+w] for w in case['weathers']] for s in case['slots']],
                    stress=stress)
    keys = ('k','alpha','model','clean','frequency','value','window','basket','design','coupon') if code == 'D-01' else (
        'm0','m1','m2','window','method')
    return {key: choice[key] for key in keys}


def record(db, row, code, data, choice, summary):
    state = row['state']
    mode = state['course']['depth']
    if mode == 'basic' or len(data.hypothesis) < 2:
        raise HTTPException(422, '专业或进阶模式需先记录假设，再运行对照。')
    args = parameters(code, state, choice, getattr(data, 'stress', 50))
    previous = state.get('run')
    if previous and previous['hypothesis'] != data.hypothesis:
        raise HTTPException(409, '已记录初判。请保留原假设，在结论中说明修正。')
    if previous and previous['params'] == args:
        return previous
    proof = dict(params=args, hypothesis=data.hypothesis, summary=summary, at=now())
    if previous:
        # 只保留同题上一次不同参数的试算；不递归复制源码和整条历史。
        proof['previous'] = {key: previous[key] for key in ('params', 'summary', 'at')}
    if mode == 'python':
        proof['script'] = source(code, state['case'], args)
    state['run'] = proof
    save(db, row['room'], row['round_no'], state)
    return proof


def confirm(code, state, data, choice):
    if not state.get('course'):
        return  # 无深度字段的原版档案
    if state['course']['depth'] == 'basic':
        if not data.hypothesis:
            raise HTTPException(422, '请选择事前判断。')
        state['hypothesis'] = data.hypothesis
        return
    proof = state.get('run')
    if (not proof or data.hypothesis != proof['hypothesis'] or
            proof['params'] != parameters(code, state, choice, getattr(data, 'stress', 50))):
        raise HTTPException(409, '还没有与当前参数一致的运行记录，请先重新运行。')
    if not data.verdict:
        raise HTTPException(422, '请结合对照结果判断原假设是否成立。')
    state.update(verdict=data.verdict, hypothesis=data.hypothesis)


def evidence(state):
    if not state.get('course'):
        return {}
    proof = state.get('run', {})
    return dict(course=state['course'], verdict=state.get('verdict'),
                experiment={k: v for k, v in proof.items() if k != 'script'})
