"""品牌命名兼容层测试：旧环境变量（ZHIXU_/LIXUE_）、旧数据库文件、旧本地存储键。"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app import env_compat  # noqa: E402


@pytest.fixture(autouse=True)
def preserve_environment():
    # migrate_legacy_env writes new keys directly, outside monkeypatch's undo log.
    with patch.dict(os.environ):
        yield


def test_prefix_constants():
    assert env_compat.OLD_PREFIX == "ZHIXU_"
    assert env_compat.TEMP_PREFIX == "LIXUE_"
    assert env_compat.NEW_PREFIX == "JINKE_"
    assert env_compat.LEGACY_DBS == ("zhixu.db", "lixue.db")
    assert env_compat.NEW_DB == "jinke.db"


def test_old_brand_env_is_mirrored(monkeypatch):
    monkeypatch.delenv("JINKE_RENDER_SERVICE_URL", raising=False)
    monkeypatch.setenv("ZHIXU_RENDER_SERVICE_URL", "http://legacy.test")
    env_compat.migrate_legacy_env()
    assert os.environ["JINKE_RENDER_SERVICE_URL"] == "http://legacy.test"


def test_temp_brand_env_is_mirrored(monkeypatch):
    monkeypatch.delenv("JINKE_VIDEO_MAX_RENDER", raising=False)
    monkeypatch.setenv("LIXUE_VIDEO_MAX_RENDER", "5")
    env_compat.migrate_legacy_env()
    assert os.environ["JINKE_VIDEO_MAX_RENDER"] == "5"


def test_new_env_wins(monkeypatch):
    monkeypatch.setenv("JINKE_VIDEO_MAX_RENDER", "3")
    monkeypatch.setenv("ZHIXU_VIDEO_MAX_RENDER", "9")
    env_compat.migrate_legacy_env()
    assert os.environ["JINKE_VIDEO_MAX_RENDER"] == "3"


def test_mirror_env_for_children():
    child = env_compat.mirror_env({"ZHIXU_VIDEO_PYTHON": "C:/py.exe", "JINKE_DSH_HOME": "/config"})
    assert child["JINKE_VIDEO_PYTHON"] == "C:/py.exe"
    assert child["ZHIXU_DSH_HOME"] == "/config"


def test_database_falls_back_to_legacy_file(tmp_path):
    (tmp_path / "zhixu.db").write_bytes(b"legacy")
    url = f"sqlite:///{tmp_path.as_posix()}/jinke.db"
    assert env_compat.migrate_legacy_database(url).endswith("zhixu.db")


def test_database_falls_back_to_temp_file(tmp_path):
    (tmp_path / "lixue.db").write_bytes(b"temp")
    url = f"sqlite:///{tmp_path.as_posix()}/jinke.db"
    assert env_compat.migrate_legacy_database(url).endswith("lixue.db")


def test_database_keeps_new_file_when_present(tmp_path):
    (tmp_path / "jinke.db").write_bytes(b"new")
    (tmp_path / "zhixu.db").write_bytes(b"old")
    url = f"sqlite:///{tmp_path.as_posix()}/jinke.db"
    assert env_compat.migrate_legacy_database(url).endswith("jinke.db")


def test_memory_database_untouched():
    assert env_compat.migrate_legacy_database("sqlite:///:memory:") == "sqlite:///:memory:"

def _make_users(path, count: int) -> None:
    import sqlite3

    connection = sqlite3.connect(path)
    connection.execute("create table user_account (id integer primary key)")
    connection.executemany("insert into user_account (id) values (?)", [(index,) for index in range(count)])
    connection.commit()
    connection.close()


def test_database_falls_back_when_new_file_is_empty(tmp_path):
    """迁移先建出了空的新库时，必须回到有账号的旧库，否则原有账号无法登录。"""
    _make_users(tmp_path / "jinke.db", 0)
    _make_users(tmp_path / "zhixu.db", 2)
    url = f"sqlite:///{tmp_path.as_posix()}/jinke.db"
    assert env_compat.migrate_legacy_database(url).endswith("zhixu.db")


def test_database_keeps_populated_new_file(tmp_path):
    _make_users(tmp_path / "jinke.db", 2)
    _make_users(tmp_path / "zhixu.db", 0)
    url = f"sqlite:///{tmp_path.as_posix()}/jinke.db"
    assert env_compat.migrate_legacy_database(url).endswith("jinke.db")
