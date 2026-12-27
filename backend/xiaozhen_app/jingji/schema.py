"""数据库建表 —— 终稿 §3.3 / §12.2。
使用 jingji.sqlite3（WAL 模式），经营账与任期表：
  rounds    轮次状态
  accounts  账户余额缓存（可从分录重建）
  entries   复式记账分录（余额由 entries 聚合，不单独维护第二份真值）
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from threading import Lock
from time import monotonic, sleep

_init_lock = Lock()

DDL = """
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS rounds (
    room        TEXT    NOT NULL,
    round_no    INTEGER NOT NULL,
    status      TEXT    NOT NULL DEFAULT 'open',  -- open | settling | closed
    started_at  TEXT    NOT NULL,
    closed_at   TEXT,
    config      TEXT    NOT NULL DEFAULT '{}',     -- JSON：时长、步长、起始日期等
    state       TEXT    NOT NULL DEFAULT '{}',     -- JSON：本轮封存的市场状态
    PRIMARY KEY (room, round_no)
);

CREATE TABLE IF NOT EXISTS accounts (
    owner   TEXT    PRIMARY KEY,
    balance INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS entries (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT    NOT NULL,           -- 经营日历日期，格式 2024-01-07
    seq     INTEGER NOT NULL DEFAULT 0, -- 同一 ts 内的顺序号
    debit   TEXT    NOT NULL,           -- 借方账户 owner
    credit  TEXT    NOT NULL,           -- 贷方账户 owner
    amount  INTEGER NOT NULL CHECK(amount > 0),
    scene   TEXT    NOT NULL DEFAULT '',-- 来源场景 ID
    ref     TEXT    NOT NULL DEFAULT '',-- 原始单据引用
    memo    TEXT    NOT NULL DEFAULT '',-- 摘要文字（前端展示）
    task    TEXT    NOT NULL DEFAULT '',-- 关联任务 ID（奖励类分录填写）
    room    TEXT    NOT NULL DEFAULT '',-- 房间号（多人局）
    round_no INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS role_records (
    id          INTEGER PRIMARY KEY,
    owner       TEXT NOT NULL,
    role        TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    ended_at    TEXT,
    decisions   INTEGER NOT NULL DEFAULT 0,
    revenue     INTEGER NOT NULL DEFAULT 0,
    profit      INTEGER NOT NULL DEFAULT 0,
    defaults    INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS current_role ON role_records(owner) WHERE ended_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_role_history ON role_records(owner, id);
CREATE INDEX IF NOT EXISTS idx_entries_debit   ON entries(debit,  ts);
CREATE INDEX IF NOT EXISTS idx_entries_credit  ON entries(credit, ts);
CREATE INDEX IF NOT EXISTS idx_entries_room    ON entries(room, round_no);
CREATE TABLE IF NOT EXISTS placements (
    owner TEXT NOT NULL, track TEXT NOT NULL, started TEXT NOT NULL, last_visit TEXT NOT NULL,
    ticket TEXT, PRIMARY KEY(owner, track)
);
CREATE UNIQUE INDEX IF NOT EXISTS placement_active ON placements(owner) WHERE ticket IS NOT NULL;
PRAGMA user_version=2;
COMMIT;
"""


def _initialize(conn: sqlite3.Connection) -> None:
    # 多人同时首次进入：仅建库时串行。跨进程争用时切换 WAL 可能不等待 busy_timeout。
    with _init_lock:
        deadline = monotonic() + 10
        while conn.execute("PRAGMA user_version").fetchone()[0] < 2:
            try:
                conn.execute("PRAGMA journal_mode=WAL").fetchone()
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY or monotonic() >= deadline:
                    raise
                sleep(.02)
                continue
            conn.executescript(DDL)
            return


def open_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        if conn.execute("PRAGMA user_version").fetchone()[0] < 2:
            _initialize(conn)
    except Exception:
        conn.close()
        raise
    return conn
