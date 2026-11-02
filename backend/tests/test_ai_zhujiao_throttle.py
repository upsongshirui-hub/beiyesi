"""Concurrent admission tests use only synthetic counters, never a supplier route."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from ai_zhujiao import luyou
from app.core import AppError
from app.models import AuthThrottle, utcnow
from app.security import digest
from test_postgresql_transfer import postgres  # noqa: F401 (opt-in disposable database)


def concurrent_admission(engine, monkeypatch, *, attempts, expired):
    AuthThrottle.__table__.create(engine, checkfirst=True)
    actor = SimpleNamespace(tenant_id=str(uuid4()), id=str(uuid4()))
    bucket = 'ask'
    key = digest('ai-zhujiao:' + bucket + ':' + actor.tenant_id + ':' + actor.id)
    now = utcnow()
    monkeypatch.setattr(luyou, 'utcnow', lambda: now)
    if attempts is not None:
        with Session(engine) as db:
            db.add(AuthThrottle(key=key, attempts=attempts,
                window_started_at=now - timedelta(minutes=2) if expired else now))
            db.commit()
    gate = Barrier(8)

    def align_write(connection, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith('INSERT INTO AUTH_THROTTLE'):
            gate.wait(timeout=15)

    def consume(_):
        with Session(engine) as db:
            try:
                luyou.throttle(db, actor, bucket, 5)
                return True
            except AppError as error:
                assert error.status == 429 and error.code == 'AI_ZHUJIAO_RATE_LIMIT'
                return False

    event.listen(engine, 'before_cursor_execute', align_write)
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(consume, range(8)))
    finally:
        event.remove(engine, 'before_cursor_execute', align_write)
    expected = 5 if attempts is None or expired else 5 - attempts
    assert sum(outcomes) == expected
    with Session(engine) as db:
        record = db.get(AuthThrottle, key)
        assert record.attempts == 5
        assert record.window_started_at == now


@pytest.mark.parametrize('attempts,expired', [(None, False), (4, False), (5, True)])
def test_sqlite_concurrent_admission_keeps_exact_minute_limit(tmp_path, monkeypatch, attempts, expired):
    engine = create_engine('sqlite:///' + str(tmp_path / 'synthetic-throttle.db'),
                           connect_args={'timeout': 20})
    try:
        concurrent_admission(engine, monkeypatch, attempts=attempts, expired=expired)
    finally:
        engine.dispose()


@pytest.mark.skipif(not os.getenv('BAYES_TEST_POSTGRES_URL'), reason='Explicit disposable PostgreSQL required')
@pytest.mark.parametrize('attempts,expired', [(None, False), (4, False), (5, True)])
def test_postgresql_concurrent_admission_keeps_exact_minute_limit(postgres, monkeypatch, attempts, expired):
    concurrent_admission(postgres, monkeypatch, attempts=attempts, expired=expired)


def test_zero_limit_rejects_and_student_and_bucket_counters_are_independent(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'synthetic-throttle.db'))
    AuthThrottle.__table__.create(engine)
    actor = SimpleNamespace(tenant_id=str(uuid4()), id=str(uuid4()))
    second = SimpleNamespace(tenant_id=actor.tenant_id, id=str(uuid4()))
    try:
        with Session(engine) as db:
            with pytest.raises(AppError) as denied:
                luyou.throttle(db, actor, 'ask', 0)
            assert denied.value.status == 429
            luyou.throttle(db, actor, 'ask', 1)
            with pytest.raises(AppError):
                luyou.throttle(db, actor, 'ask', 1)
            luyou.throttle(db, actor, 'tts', 1)
            luyou.throttle(db, second, 'ask', 1)
    finally:
        engine.dispose()
