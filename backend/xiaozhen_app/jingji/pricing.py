"""D-03 动态定价。固定同一客群作三次对照，基准订单优先取本人已封存记录。"""
from __future__ import annotations

from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import analysis_recipe, market, service
from .round import get_round_state

SLOTS = ['清晨', '早高峰', '午间', '下午', '晚高峰', '夜间']
WEATHERS = ['晴', '小雨', '大雨']
KEYS = [f'{slot}|{weather}' for slot in SLOTS for weather in WEATHERS]


class Grid(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    prices: dict[str, int] = Field(min_length=18, max_length=18)
    ethics: list[Literal['合理', '需审查']] = Field(default_factory=list, max_length=3)


def pricing_case(db, owner, last, course=None):
    if last:
        return {**last['case'], 'prices': last['choice']['prices']}
    source, count = '规则代理 · 18 小镇币基准', 1000
    for mode, name in [('solo', '正式经营'), ('trial', '三轮试玩')]:
        latest = get_round_state(db, service.room_for(owner, mode))
        if latest:
            number = latest['round_no'] - int(latest['status'] == 'open')
            if number:
                row = get_round_state(db, latest['room'], number)
                count = row['state']['result']['demand']
                source = f"{name} · 第 {row['state']['week']} 轮"
                break
    segment = service.latest(db, owner, 'D-01')
    if course and segment.get('course') != course:
        segment = {}
    if segment.get('course'):
        week = segment['case']['weeks'][-1]
        count = week.get('demand', week['sold'])
        source = f"{segment['_reference']} · {segment['case']['source']}第 {week['week']} 周需求 {count} 杯"
    # 账本只有周级总需求，不伪造时段历史：明示这是对总量的教学拆分。
    weights = [t * w for t in (10, 24, 18, 16, 21, 11) for w in (5, 3, 2)]
    bins = market.allocate([n * 10 for n in weights], count, 0)
    # 用本人上一环“仅促销”分组占比作为敏感客群的教学代理，三轮内不变。
    ratio = None
    if segment:
        groups = segment['result']['rows']
        ratio = groups[2][1] / sum(row[1] for row in groups)
    return dict(source=source, sensitive=ratio, slots=SLOTS, weathers=WEATHERS, prices=dict.fromkeys(KEYS, 18),
                heat=[bins[i:i+3] for i in range(0, 18, 3)])


def evaluate(case, plan: Grid, week, preview=False, stress=50):
    prices = plan.prices
    if set(prices) != set(KEYS) or any(not 12 <= v <= 28 for v in prices.values()):
        raise HTTPException(422, '请填写全部 18 格，价格范围为 12 至 28。')
    if week == 3 and max(prices.values()) * 10 > min(prices.values()) * 13:
        raise HTTPException(422, '最高价不能超过最低价的 1.3 倍。')
    if not preview and len(plan.ethics) != (3 if week == 2 else 0):
        raise HTTPException(422, '请逐条判断消费者意见。')
    grid = [[prices[f'{s}|{w}'] for w in WEATHERS] for s in SLOTS]
    test = analysis_recipe.price_test(case['heat'], case.get('sensitive'), grid, stress)
    obs = test['observed']
    by_slot = [dict(slot=slot, sold=sold, switched=switched)
               for slot, (sold, switched) in zip(SLOTS, obs['slots'])]
    lost = obs['lost']
    potential = obs['cups'] + lost
    return dict(cups=obs['cups'], revenue=obs['revenue'], potential=potential, lost=lost,
                baseline=test['baseline'], by_slot=by_slot, passed=lost * 5 <= potential, comparison=test)
