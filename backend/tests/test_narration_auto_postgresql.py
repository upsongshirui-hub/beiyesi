"""Opt-in disposable PostgreSQL import, concurrency and recovery acceptance."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, select

from app import site_archive as site
from app.database_transfer import TransferError, _schema, readonly_source, transfer
from app.document_repository import DocumentRepository, records
from app.document_transfer import apply as import_documents
from app.narration_auto_repository import (
    EVENT_FAMILY, FAMILIES, NarrationAutoRepository, storage_mode,
)
from app.narration_auto_transfer import apply as import_automatic_redo
from test_document_postgresql import document_fixture
from test_postgresql_transfer import postgres  # noqa: F401 (opt-in fixture)

pytestmark = pytest.mark.skipif(not os.getenv('BAYES_TEST_POSTGRES_URL'),
                               reason='Explicit local disposable PostgreSQL required')


def automatic_redo_fixture(tmp_path, *, imported=True):
    path, data, actor, source_id = document_fixture(tmp_path)
    engine = create_engine('sqlite:///'+path.as_posix())
    with engine.begin() as db:
        schema = _schema(db)
        user = dict(db.execute(select(schema.tables['user_account'])).mappings().one())
        member = dict(db.execute(select(schema.tables['tenant_member'])).mappings().one())
        user.update(id=str(uuid4()), login_name='fixture.second.teacher')
        member.update(id=str(uuid4()), user_id=user['id'], display_name='另一个合成教师')
        db.execute(schema.tables['user_account'].insert().values(**user))
        db.execute(schema.tables['tenant_member'].insert().values(**member))
    second = SimpleNamespace(id=member['id'], tenant_id=member['tenant_id'])
    historical = {
        'at':datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'tenant_id':actor.tenant_id, 'owner_id':actor.id, 'source_document_id':source_id,
        'section_block_ids':['fixture-section'], 'scheduled_jobs':[], 'auto_redo':False,
    }
    preferences = {
        actor.id:{'auto_redo':False, 'updated_at':historical['at']},
        second.id:{'auto_redo':True, 'updated_at':historical['at']},
    }
    (data/'narration/narration_prefs.json').write_text(
        json.dumps(preferences, ensure_ascii=False), encoding='utf-8')
    # Equal historical events are separate occurrences, not a deduplication key.
    (data/'narration/narration_auto_redo.json').write_text(
        json.dumps([historical, historical], ensure_ascii=False), encoding='utf-8')
    assert import_documents(engine, data)['all_records_match']
    if imported:
        assert import_automatic_redo(engine, data)['all_records_match']
    engine.dispose()
    return path, data, actor, second, historical


def repository(engine, data):
    return NarrationAutoRepository(DocumentRepository(engine).bind(data/'narration', 'narration'))


def test_postgresql_transfer_and_concurrent_events_preserve_teacher_preferences(tmp_path, postgres):
    path, data, actor, second, historical = automatic_redo_fixture(tmp_path)
    with readonly_source(path) as source:
        report = transfer(source, postgres, data)
    assert report['narration_auto_storage'] == 'database'
    store = repository(postgres, data)
    assert store.read_preferences(actor)['auto_redo'] is False
    assert store.read_preferences(second)['auto_redo'] is True
    assert store.read_events() == [historical, historical]
    gate = Barrier(8)

    def append(index):
        own_store = repository(postgres, data)
        gate.wait(timeout=15)
        owner = actor if index % 2 == 0 else second
        own_store.write_preferences(owner, owner is second)
        own_store.append_event(dict(historical, section_block_ids=[f'concurrent-{index}']))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(append, range(8)))
    events = store.read_events()
    assert len(events) == 10 and events[:2] == [historical, historical]
    assert {row['section_block_ids'][0] for row in events[2:]} == {f'concurrent-{i}' for i in range(8)}
    assert store.read_preferences(actor)['auto_redo'] is False
    assert store.read_preferences(second)['auto_redo'] is True
    outsider = SimpleNamespace(id=actor.id, tenant_id='unrelated-tenant')
    assert store.read_preferences(outsider) == {'auto_redo':True, 'updated_at':None}
    with postgres.connect() as db:
        assert storage_mode(db) == 'database'
        payloads = db.execute(select(records.c.payload).where(records.c.family == EVENT_FAMILY)
                             .order_by(records.c.record_id)).scalars().all()
    assert [value['sequence'] for value in payloads] == list(range(1,11))


def test_postgresql_automatic_redo_import_failure_rolls_back_only_new_records(tmp_path, postgres):
    path, data, _, _, _ = automatic_redo_fixture(tmp_path, imported=False)
    with readonly_source(path) as source:
        transfer(source, postgres, data)
    with postgres.connect() as db:
        before = [dict(row) for row in db.execute(select(records)).mappings()]
    inserted = 0

    def fail_midway(connection, cursor, statement, parameters, context, many):
        nonlocal inserted
        if statement.startswith('INSERT INTO document_record'):
            inserted += 1
            if inserted == 3:
                raise RuntimeError('synthetic-private-password-and-lesson-must-not-escape')

    event.listen(postgres, 'before_cursor_execute', fail_midway)
    try:
        with pytest.raises(TransferError) as error:
            import_automatic_redo(postgres, data)
        assert 'synthetic-private' not in str(error.value)
    finally:
        event.remove(postgres, 'before_cursor_execute', fail_midway)
    with postgres.connect() as db:
        after = [dict(row) for row in db.execute(select(records)).mappings()]
        assert sorted(before, key=repr) == sorted(after, key=repr)
        assert not db.execute(select(records.c.record_id).where(records.c.family.in_(FAMILIES))).first()
        assert storage_mode(db) == 'json'
    assert import_automatic_redo(postgres, data)['all_records_match']
    with pytest.raises(TransferError):
        import_automatic_redo(postgres, data)


def test_postgresql_serializes_duplicate_automatic_redo_imports(tmp_path, postgres):
    path, data, _, _, _ = automatic_redo_fixture(tmp_path, imported=False)
    with readonly_source(path) as source:
        transfer(source, postgres, data)
    gate = Barrier(2)

    def synchronize(connection, cursor, statement, parameters, context, many):
        if 'pg_advisory_xact_lock(7328104201104)' in statement:
            gate.wait(timeout=15)

    def perform(_):
        try:
            import_automatic_redo(postgres, data)
            return 'applied'
        except TransferError:
            return 'refused'

    event.listen(postgres, 'before_cursor_execute', synchronize)
    try:
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(perform, range(2))) == ['applied','refused']
    finally:
        event.remove(postgres, 'before_cursor_execute', synchronize)
    assert len(repository(postgres, data).read_events()) == 2


def test_postgresql_backup_sqlite_restore_retains_disabled_preference_and_login(tmp_path, postgres):
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.main import create_app
    from test_database_transfer import PASSWORD

    path, data, actor, _, historical = automatic_redo_fixture(tmp_path)
    with readonly_source(path) as source:
        transfer(source, postgres, data)
    url = postgres.url.render_as_string(hide_password=False)
    archive = tmp_path/'from-postgres.zip'
    site.backup(url, data, output=archive, apply=True)
    destination = tmp_path/'restored'
    report = site.restore(archive, destination, apply=True)
    assert report['narration_auto_storage'] == 'database'
    assert site.check_restored(archive, destination)['all_checksums_match']
    settings = Settings(
        database_url='sqlite:///'+(destination/'database.sqlite').as_posix(),
        tenant_id=actor.tenant_id, document_storage='database', narration_auto_storage='database',
        generation_execution='worker', qmd_storage_dir=str(destination/'data/materials'),
        media_storage_dir=str(destination/'data/media'), ocr_queue_dir=str(destination/'data/ocr-queue'),
        allowed_origins=['http://testserver'])
    incorrect = deepcopy(settings)
    incorrect.narration_auto_storage = 'json'
    with pytest.raises(ValueError, match='preference mode'):
        site.guard_startup(incorrect)
    app = create_app(settings)
    try:
        with TestClient(app) as client:
            response = client.post('/api/v1/auth/login', json={
                'login_name':'fixture.teacher', 'password':PASSWORD, 'requested_portal':'teacher'},
                headers={'Origin':'http://testserver'})
            assert response.status_code == 200, response.text
            preference = client.get('/api/v1/narration-preferences')
            assert preference.status_code == 200 and preference.json()['auto_redo'] is False
            ledger = client.get('/api/v1/narration-auto-redo')
            assert ledger.status_code == 200 and ledger.json()['events'] == [historical,historical]
            assert client.get('/api/v1/teacher/published-courses').status_code == 200
    finally:
        app.state.engine.dispose()
