"""Opt-in real PostgreSQL metadata CAS, import serialization and DB transfer."""
from concurrent.futures import ThreadPoolExecutor
import os
import shutil
from threading import Barrier
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event, select

from app.core import AppError
from app.database_transfer import TransferError, readonly_source, transfer
from app.document_repository import DocumentRepository, records, stores
from app.document_transfer import apply
from app.narration_store import NarrationStore
from app.qmd import DirectoryConfirmation, QmdStore, parse_source
from test_database_transfer import snapshot
from test_postgresql_transfer import postgres
from test_qmd_api import sample_docx

pytestmark = pytest.mark.skipif(not os.getenv('BAYES_TEST_POSTGRES_URL'),
                               reason='Explicit local disposable PostgreSQL required')


def document_fixture(tmp_path):
    path, data, rows = snapshot(tmp_path)
    actor = SimpleNamespace(id=rows['tenant_member']['id'], tenant_id=rows['tenant_member']['tenant_id'])
    store = QmdStore(data/'materials')
    raw = sample_docx()
    source = parse_source(raw, 'fixture.docx')
    source_id = source.source_document_id
    store.add(source, raw, actor)
    store.confirm(source_id, DirectoryConfirmation(selected_node_ids=[], include_full_text=True,
        course_title='迁移合成课程', chapter_title='时间序列', audience='本科生', learning_objectives=['理解预测']))
    ns = NarrationStore(data/'narration')
    ns.save({'id':'nar_fixture','tenant_id':actor.tenant_id,'owner_id':actor.id,'source_document_id':source_id,
             'section_block_id':'fixture-section','status':'ready','scenes':[]})
    return path, data, actor, source_id


def test_postgresql_transfer_preserves_document_payloads_and_versions(tmp_path, postgres):
    path, data, actor, source_id = document_fixture(tmp_path)
    sqlite = create_engine('sqlite:///'+path.as_posix())
    assert apply(sqlite, data)['all_records_match']
    sqlite.dispose()
    with readonly_source(path) as source:
        result = transfer(source, postgres, data)
    assert result['include_document_tables'] and len(result['tables']) == 30
    repo = DocumentRepository(postgres)
    store = QmdStore(data/'materials', collection=repo.bind(data/'materials', 'materials'), load_jobs=False)
    assert store.owned(source_id, actor)['confirmation'].course_title == '迁移合成课程'
    assert len(store.revisions(store.get(source_id))) == 1
    with postgres.connect() as db:
        assert len(db.execute(select(stores)).all()) == 2
    a, b = store.get(source_id), store.get(source_id)
    gate = Barrier(2)
    def write(value):
        gate.wait()
        try:
            store.new_revision(value, 'fixture')
            return 'saved'
        except AppError as error:
            return error.code
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(write, [a,b])) == ['DOCUMENT_CONFLICT','saved']
    assert len(store.revisions(store.get(source_id))) == 2
    ns = NarrationStore(data/'narration', collection=repo.bind(data/'narration', 'narration'), load_jobs=False)
    old = ns.get('nar_fixture', actor)
    ns.delete(old)
    with pytest.raises(AppError):
        ns.save(old)
    assert ns.list_for(actor, source_id) == []


def test_postgresql_serializes_imports_from_two_different_snapshots(tmp_path, postgres):
    path, data, _, _ = document_fixture(tmp_path)
    with readonly_source(path) as source:
        transfer(source, postgres, data)
    other = tmp_path/'other-data'
    shutil.copytree(data, other)
    gate = Barrier(2)
    def synchronize(connection, cursor, statement, params, context, many):
        if 'pg_advisory_xact_lock(7328104201102)' in statement:
            gate.wait(timeout=10)
    event.listen(postgres, 'before_cursor_execute', synchronize)
    def run(root):
        try:
            apply(postgres, root)
            return 'applied'
        except TransferError:
            return 'refused'
    try:
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(run, [data,other])) == ['applied','refused']
    finally:
        event.remove(postgres, 'before_cursor_execute', synchronize)
    with postgres.connect() as db:
        assert len(db.execute(select(stores)).all()) == 2
        assert len(db.execute(select(records)).all()) == 3


def test_postgresql_document_import_failure_rolls_back_registration_and_records(tmp_path, postgres):
    path, data, _, _ = document_fixture(tmp_path)
    with readonly_source(path) as source:
        transfer(source, postgres, data)
    def fail(connection, cursor, statement, params, context, many):
        if statement.startswith('INSERT INTO document_record'):
            raise RuntimeError('synthetic-private-record-do-not-print')
    event.listen(postgres, 'before_cursor_execute', fail)
    try:
        with pytest.raises(TransferError) as error:
            apply(postgres, data)
        assert 'synthetic-private' not in str(error.value)
    finally:
        event.remove(postgres, 'before_cursor_execute', fail)
    from sqlalchemy import inspect
    assert not {'document_store','document_record'} & set(inspect(postgres).get_table_names())
    assert apply(postgres, data)['all_records_match']
