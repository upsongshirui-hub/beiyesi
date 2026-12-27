"""仅接受学生决策。由平台会话派生账户和房间，不提供客户端记账或配置接口。"""
from __future__ import annotations

import json
from contextlib import closing, contextmanager
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import career, depth as course, finance, labs, market, npc_econ, service
from .round import atomic, get_round_state
from .schema import open_db

router = APIRouter(prefix='/api/jingji')


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, str_strip_whitespace=True)


class Room(Strict):
    mode: Literal['solo', 'trial'] = 'solo'


class OpenMarket(Room):
    compact: bool = False


class Placement(Strict):
    track: Literal['cafe', 'bank', 'supply', 'competition', 'digital'] | None


class Personal(Strict):
    action: Literal['deposit', 'withdraw', 'badge']
    amount: int = Field(ge=1, le=1000000)
    version: int = Field(ge=0)


class Loan(Strict):
    round_no: int = Field(ge=1, le=16)
    step: Literal['apply', 'audit', 'supplement', 'sign', 'draw']
    receipts: int | None = Field(default=None, ge=0, le=50000)
    purchases: int | None = Field(default=None, ge=0, le=30000)
    amount: int = Field(default=0, ge=0, le=5000, multiple_of=100)

    @model_validator(mode='after')
    def application(self):
        if bool(self.amount) != (self.step == 'apply'):
            raise ValueError('仅申请时填写金额，以百为单位')
        if self.step == 'supplement':
            if self.receipts is None or self.purchases is None:
                raise ValueError('请同时附上本周预计回款和采购付款。')
        elif self.receipts is not None or self.purchases is not None:
            raise ValueError('仅补件时填写现金预算。')
        return self


class Role(Strict):
    role: Literal['咖啡店店长'] | None


class Round(Room):
    round_no: int = Field(ge=1)


class Hypothesis(Strict):
    strategy: Literal['降价','维持','提价','先调查']
    demand: Literal['升','平','降']
    sold: Literal['升','平','降']
    profit: Literal['升','平','降']
    cash: Literal['升','平','降']


class Plan(Strict):
    beans: int = Field(ge=0, le=30000, multiple_of=20)
    fresh: int = Field(ge=0, le=1500)
    shifts: Literal[1, 2, 3]
    price: int = Field(ge=14, le=24)
    forecast: int = Field(ge=0, le=1500)
    reason: str = Field(max_length=180)
    hypothesis: Hypothesis | None = None
    deferred: bool | None = None
    report_no: int | None = Field(default=None, ge=1, le=1000000)


class Order(Round):
    decision: Plan
    loan_revision: int = Field(default=0, ge=0)


class Review(Round):
    evidence: list[Literal['order', 'sales', 'bank', 'quote']] = Field(min_length=2, max_length=4)
    comparison: Literal['credit', 'beans', 'price']
    note: str = Field(min_length=2, max_length=300)

    @model_validator(mode='after')
    def distinct(self):
        if len(set(self.evidence)) != len(self.evidence):
            raise ValueError('需要不同来源的证据')
        return self


class Lab(Strict):
    step: Literal['open', 'seal', 'next', 'preview', 'run'] = 'open'
    depth: course.Depth | None = None
    verdict: course.Verdict | None = None
    hypothesis: str = Field(default='', max_length=180)
    stress: int = Field(default=50, ge=0, le=100)
    round_no: int = Field(default=0, ge=0)
    choice: dict = Field(default_factory=dict)
    reason: str = Field(default='', max_length=180)


class Sale(Strict):
    pid: str = Field(min_length=1, max_length=128)
    round_no: int = Field(ge=1)


@contextmanager
def session(request, *, write=True, bags=False):
    identity = getattr(request.state, 'economy_owner', None)
    if not identity:
        raise HTTPException(401, '请先登录学生账号。')
    town = request.app.state.town
    with closing(open_db(request.app.state.jingji_path)) as db:
        if bags:
            db.execute('ATTACH DATABASE ? AS town_bag', (str(town.bag_db),))
        if write:
            with atomic(db):
                yield db, identity, town
        else:
            db.execute('BEGIN')
            yield db, identity, town


@router.post('/placement')
def placement(data: Placement, request: Request):
    with session(request) as (conn, owner, _):
        return career.placement(conn, owner, data.track, request.headers.get(career.HEADER))


@router.post('/personal')
def personal(data: Personal, request: Request):
    with session(request) as (conn, owner, town):
        current = service.start(conn, owner, 'solo', town.clock.snapshot())
        finance.personal(conn, owner, current, data, service.wallet(conn, owner))
        return service.wallet(conn, owner)


@router.post('/loan')
def loan(data: Loan, request: Request):
    with session(request) as (conn, owner, town):
        career.require(conn, owner, request, 'solo')
        if not service.term(conn, owner):
            raise HTTPException(403, '经营贷仅限正式在任店长办理。')
        current = service.require_round(conn, owner, 'solo', data.round_no)
        finance.loan(conn, current, data.step, data.amount, data.receipts, data.purchases)
        return service.view(conn, owner, 'solo', town.world.fish)


@router.post('/open')
def open_market(data: OpenMarket, request: Request):
    with session(request) as (conn, owner, town):
        career.require(conn, owner, request, data.mode)
        service.start(conn, owner, data.mode, town.clock.snapshot())
        return service.view(conn, owner, data.mode, town.world.fish, compact=data.compact)


@router.get('/wallet/{student}')
def read_wallet(student: str, request: Request):
    if student != 'student:' + request.state.platform_xh:
        raise HTTPException(403, '只能查看本人的钱包。')
    with session(request, write=False) as (conn, owner, _):
        return service.wallet(conn, owner)


@router.post('/role')
def change_role(data: Role, request: Request):
    with session(request) as (conn, owner, town):
        service.start(conn, owner, 'solo', town.clock.snapshot())
        career.require(conn, owner, request, 'solo')
        service.change_role(conn, owner, data.role)
        return service.view(conn, owner, 'solo', town.world.fish)


@router.post('/preview')
def preview(data: Order, request: Request):
    with session(request, write=False) as (conn, owner, _):
        career.require(conn, owner, request, data.mode)
        current = service.require_round(conn, owner, data.mode, data.round_no)
        if current['status'] != 'open':
            raise HTTPException(409, '本轮已封存，请查看回执。')
        if current['state'].get('loan', {}).get('revision', 0) != data.loan_revision:
            raise HTTPException(409, '本周经营贷状态已改变，请重新核对。')
        opening, plan = current['state']['opening'], data.decision.model_dump(exclude_none=True)
        service.check_contract(data.mode, current, plan)
        return dict(**market.preview(opening, plan), scenarios=market.scenarios(opening, plan, current['state']['week']),
                    migration=market.bottlenecks() if data.mode=='trial' and current['state']['week']==1 else [])


@router.post('/settle')
def settle(data: Order, request: Request):
    if len(data.decision.reason) < 2:
        raise HTTPException(422, '封存前请填写预期依据。')
    with session(request) as (conn, owner, town):
        career.require(conn, owner, request, data.mode)
        service.seal(conn, owner, data.mode, data.round_no, data.decision.model_dump(exclude_none=True), data.loan_revision)
        return service.view(conn, owner, data.mode, town.world.fish)


@router.post('/review')
def review(data: Review, request: Request):
    with session(request) as (conn, owner, town):
        career.require(conn, owner, request, data.mode)
        service.review(conn, owner, data.mode, data.round_no,
                       data.model_dump(exclude={'mode', 'round_no'}), town.clock.snapshot())
        return service.view(conn, owner, data.mode, town.world.fish)


@router.post('/retry')
def retry(data: Round, request: Request):
    if data.mode != 'trial':
        raise HTTPException(403, '只能重新试玩，不能重置正式账本。')
    with session(request) as (conn, owner, town):
        career.require(conn, owner, request, 'trial')
        service.retry_trial(conn, owner, data.round_no, town.clock.snapshot())
        return service.view(conn, owner, data.mode, town.world.fish)


@router.post('/lab/{code}')
def lab(code: labs.Code, data: Lab, request: Request):
    with session(request, write=data.step != 'preview') as (conn, owner, _):
        career.require(conn, owner, request, code)
        return labs.run(conn, owner, code, data)


@router.post('/fish')
async def sell(data: Sale, request: Request):
    # 与原钓鱼/采集处理同在事件循环中：读包至提交之间不让出玩家状态。
    town = request.app.state.town
    player = town.players.get(data.pid)
    if not player or player.economy_owner != request.state.economy_owner:
        raise HTTPException(403, '请使用自己的小镇角色。')
    x, y = town.world.buildings['fishmarket']['door']
    if abs(player.i - x) + abs(player.j - y) > 1 or player.fishing:
        raise HTTPException(409, '请先收竿并走到周伯渔市门口。')
    with session(request, bags=True) as (conn, owner, _):
        current = service.require_round(conn, owner, 'solo', data.round_no)
        if conn.execute("SELECT 1 FROM entries WHERE room=? AND round_no=? AND scene='fish'",
                        (current['room'], data.round_no)).fetchone():
            raise HTTPException(409, '本轮已经售过鱼了。')
        row = conn.execute('SELECT inventory FROM town_bag.bags WHERE key=? AND owner=?',
                           (player.save_key, player.owner)).fetchone()
        if not row or json.loads(row[0]) != player.inventory:
            raise HTTPException(409, '背包已更新，请重新进入小镇。')
        inventory = json.loads(row[0])
        board = npc_econ.fish_board(current['state']['npcs']['zhoubo'], town.world.fish)
        lines = []
        for fish in town.world.fish:
            key = fish['id']
            quantity = inventory.pop(key, 0)
            if quantity:
                unit = board['prices'][key]
                lines.append(dict(id=key, name=fish['name'], count=quantity, price=unit, amount=quantity * unit))
        if not lines:
            raise HTTPException(409, '背包里还没有渔获。')
        count = sum(row['count'] for row in lines)
        amount = sum(row['amount'] for row in lines)
        detail = '、'.join(f"{row['name']} {row['count']}条×{row['price']}" for row in lines)
        coins = service.pay_fish(conn, owner, amount, current, '周伯渔市 · ' + detail)
        conn.execute('UPDATE town_bag.bags SET inventory=? WHERE key=?',
                     (json.dumps(inventory), player.save_key))
        wallet = service.wallet(conn, owner)
    player.inventory = inventory
    return dict(wallet=wallet, inventory=inventory, count=count, amount=amount, coins=coins, lines=lines)


def private_quote(request, npc):
    with session(request, write=False) as (conn, owner, town):
        current = get_round_state(conn, service.room_for(owner, 'solo'))
        if not current:
            return None
        quote = current['state']['npcs'][npc]
        if npc == 'zhoubo':
            quote = npc_econ.fish_board(quote, town.world.fish)
            quote['by_name'] = {f['name']: quote['prices'][f['id']] for f in town.world.fish}
        return quote
