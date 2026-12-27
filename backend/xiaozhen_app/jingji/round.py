"""轮次状态管理与原子结算 —— 终稿 §2.1 / §12.2。

原子结算流程：冻结输入 → 计算 → 校验 → 提交 → 推送。
失败时回滚到上一个完整状态，不写入任何中间结果。

经营日历：每轮覆盖 7 个经营日，默认起点 2024-01-01。
  第 N 轮对应 start_date + (N-1)*7 天 … start_date + N*7 - 1 天。
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

DEFAULT_CONFIG = {
    "minutes_per_round": 15,       # 管理端可改为 10
    "days_per_round": 7,
    "start_date": "2024-01-01",    # 经营日历起点
    "total_rounds": 16,
}


# ---------------------------------------------------------------- 查询助手
def _get_round(conn: sqlite3.Connection, room: str, round_no: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM rounds WHERE room=? AND round_no=?", (room, round_no)
    ).fetchone()


def _latest_round(conn: sqlite3.Connection, room: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM rounds WHERE room=? ORDER BY round_no DESC LIMIT 1", (room,)
    ).fetchone()


def _config(row: sqlite3.Row) -> dict:
    return {**DEFAULT_CONFIG, **json.loads(row["config"])}


def _state(row: sqlite3.Row) -> dict:
    return json.loads(row["state"])


def round_dates(config: dict, round_no: int) -> tuple[date, date]:
    """返回第 round_no 轮的 (start, end) 经营日期（含首尾）。"""
    base = date.fromisoformat(config["start_date"])
    dpw = config["days_per_round"]
    start = base + timedelta(days=(round_no - 1) * dpw)
    end = start + timedelta(days=dpw - 1)
    return start, end


# ---------------------------------------------------------------- 轮次生命周期
def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def atomic(conn):
    """先锁定再读版本；嵌套的开轮、分录和任期操作只由最外层提交。"""
    if conn.in_transaction:
        yield
        return
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        yield


def open_round(conn: sqlite3.Connection, room: str, config_override=None, *, state=None) -> dict:
    with atomic(conn):
        latest = _latest_round(conn, room)
        if latest and latest["status"] == "open":
            return _round_view(latest)
        number = latest["round_no"] + 1 if latest else 1
        config = _config(latest) if latest else DEFAULT_CONFIG
        config = {**config, **(config_override or {})}
        conn.execute(
            "INSERT INTO rounds(room,round_no,status,started_at,config,state) VALUES(?,?,'open',?,?,?)",
            (room, number, now(), json.dumps(config), json.dumps(state or {}, ensure_ascii=False)))
        return _round_view(_get_round(conn, room, number))


def transfer(conn, room, number, ts, seq, *, debit, credit, amount, scene='', ref='', memo='', task=''):
    if not debit or not credit or debit == credit or type(amount) is not int or amount <= 0:
        raise ValueError('分录必须有不同的借贷账户和正整数金额')
    conn.execute(
        'INSERT INTO entries(ts,seq,debit,credit,amount,scene,ref,memo,task,room,round_no) '
        'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
        (ts, seq, debit, credit, amount, scene, ref, memo, task, room, number))
    conn.executemany(
        'INSERT INTO accounts(owner,balance) VALUES(?,?) '
        'ON CONFLICT(owner) DO UPDATE SET balance=balance+excluded.balance',
        [(debit, -amount), (credit, amount)])


def settle_round(conn: sqlite3.Connection, room: str, round_no: int, compute_fn) -> dict:
    """锁住期初、结算、过账和封存。没有可见的中间状态；重试返回原回执。"""
    with atomic(conn):
        row = _get_round(conn, room, round_no)
        if not row:
            raise ValueError('轮次不存在')
        if row['status'] == 'closed':
            return _round_view(row)
        if row['status'] != 'open':
            raise ValueError('不是开放的轮次')
        cfg = _config(row)
        state, entries = compute_fn(_state(row), cfg)
        ts = round_dates(cfg, round_no)[1].isoformat()
        for seq, entry in enumerate(entries):
            if not {'debit', 'credit', 'amount'} <= entry.keys():
                raise ValueError('缺失分录字段')
            transfer(conn, room, round_no, ts, seq, **entry)
        conn.execute("UPDATE rounds SET status='closed',closed_at=?,state=? WHERE room=? AND round_no=?",
                     (now(), json.dumps(state, ensure_ascii=False), room, round_no))
        return _round_view(_get_round(conn, room, round_no))


def get_round_state(conn: sqlite3.Connection, room: str, round_no: int | None = None) -> dict:
    row = _latest_round(conn, room) if round_no is None else _get_round(conn, room, round_no)
    if not row:
        return {}
    return _round_view(row)


# ---------------------------------------------------------------- 账本查询
def balance(conn: sqlite3.Connection, owner: str) -> int:
    return conn.execute(
        'SELECT COALESCE(SUM(CASE WHEN debit=? THEN -amount ELSE amount END),0) '
        'FROM entries WHERE debit=? OR credit=?', (owner, owner, owner)).fetchone()[0]


def wallet_entries(conn: sqlite3.Connection, owner: str, limit: int = 20) -> list[dict]:
    """返回最近 N 条与该 owner 有关的分录，附带滚动余额。"""
    rows = conn.execute(
        "SELECT * FROM entries WHERE debit=? OR credit=? ORDER BY id DESC LIMIT ?",
        (owner, owner, limit)
    ).fetchall()
    bal = balance(conn, owner)
    out = []
    for r in rows:
        sign = -1 if r["debit"] == owner else 1
        out.append({
            "ts": r["ts"],
            "scene": r["scene"],
            "memo": r["memo"],
            "amount": sign * r["amount"],
            "balance": bal,
        })
        bal -= sign * r["amount"]
    return out


def issue_initial(conn: sqlite3.Connection, owner: str, amount: int = 200, scene: str = "init") -> bool:
    with atomic(conn):
        if conn.execute('SELECT 1 FROM entries WHERE credit=? AND scene=? LIMIT 1', (owner, scene)).fetchone():
            return False
        transfer(conn, '', 0, DEFAULT_CONFIG['start_date'], 0, debit='platform', credit=owner,
                 amount=amount, scene=scene, memo=f'居民安家金 · {amount} 小镇币')
        return True


def closed_rounds(conn, room):
    rows = conn.execute("SELECT * FROM rounds WHERE room=? AND status='closed' ORDER BY round_no", (room,))
    return [_round_view(row) for row in rows]


def _round_view(row: sqlite3.Row) -> dict:
    cfg = _config(row)
    start_d, end_d = round_dates(cfg, row["round_no"])
    return {
        "room": row["room"],
        "round_no": row["round_no"],
        "status": row["status"],
        "started_at": row["started_at"],
        "closed_at": row["closed_at"],
        "config": cfg,
        "state": json.loads(row["state"]),
        "date_start": start_d.isoformat(),
        "date_end": end_d.isoformat(),
    }
