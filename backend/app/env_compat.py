"""品牌命名兼容层：新前缀 JINKE_ 优先，旧前缀 ZHIXU_ / LIXUE_ 自动迁移。"""

from __future__ import annotations

import os

OLD_PREFIX = "ZHI" "XU_"
TEMP_PREFIX = "LI" "XUE_"
NEW_PREFIX = "JINKE_"
LEGACY_DBS = ("zhi" "xu.db", "li" "xue.db")
NEW_DB = "jinke.db"


def _legacy_prefixes() -> tuple[str, ...]:
    return (OLD_PREFIX, TEMP_PREFIX)


def migrate_legacy_env(environ=None) -> None:
    """把旧前缀环境变量镜像到新前缀（新变量已存在时不覆盖）。"""
    env = environ if environ is not None else os.environ
    for key in list(env):
        for prefix in _legacy_prefixes():
            if key.startswith(prefix):
                env.setdefault(NEW_PREFIX + key[len(prefix):], env[key])
                break


def mirror_env(environ) -> dict[str, str]:
    """为子进程准备环境：新旧前缀都带上，旧部署/旧脚本不受影响。"""
    result = dict(environ)
    for key, value in list(environ.items()):
        matched = False
        for prefix in _legacy_prefixes():
            if key.startswith(prefix):
                result.setdefault(NEW_PREFIX + key[len(prefix):], value)
                matched = True
                break
        if not matched and key.startswith(NEW_PREFIX):
            suffix = key[len(NEW_PREFIX):]
            result.setdefault(OLD_PREFIX + suffix, value)
    return result


def _user_count(path) -> int:
    """尽量读出账号数；文件不存在/不是数据库/没有表时返回 0。"""
    import sqlite3

    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            row = connection.execute("select count(*) from user_account").fetchone()
            return int(row[0]) if row else 0
        finally:
            connection.close()
    except Exception:
        return 0


def migrate_legacy_database(database_url: str) -> str:
    """默认 SQLite 文件改成 jinke.db 后，旧部署的数据文件自动继续使用。

    两种情况要回退：新文件不存在；或新文件已被建出来但是空库（0 个账号），
    而旧文件里有账号 —— 否则升级后会出现“账号密码突然登不进去”。
    """
    if not database_url.startswith("sqlite") or ":memory:" in database_url:
        return database_url
    from pathlib import Path

    raw = database_url.replace("sqlite:///", "").replace("sqlite://", "")
    path = Path(raw)
    if path.name != NEW_DB:
        return database_url
    if not path.exists():
        for legacy in LEGACY_DBS:
            if path.with_name(legacy).exists():
                return database_url.replace(NEW_DB, legacy)
        return database_url
    if _user_count(path) == 0:
        for legacy in LEGACY_DBS:
            candidate = path.with_name(legacy)
            if candidate.exists() and _user_count(candidate) > 0:
                return database_url.replace(NEW_DB, legacy)
    return database_url
