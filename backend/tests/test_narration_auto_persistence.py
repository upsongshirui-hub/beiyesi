"""Synthetic import, concurrency, auth and recovery of narration preferences."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event, select

from app.database_transfer import TransferError
from app.document_repository import DocumentRepository, records
from app.document_transfer import apply as import_documents
from app.narration_auto_repository import NarrationAutoRepository, bind_for_app, storage_mode
from app.narration_auto_transfer import apply, check
from test_document_postgresql import document_fixture
from test_document_repository import enable
from test_m1 import ok, setup, teacher
from test_narration import course
from test_narration_auto_redo import _edit_heading
from test_narration_estimate import _generate_all, _ids


def fixture(tmp_path, *, history=True):
    path, data, actor, source_id = document_fixture(tmp_path)
    engine = create_engine('sqlite:///'+path.as_posix())
    import_documents(engine, data)
    record = {'at':'2026-11-02T01:02:03+00:00','tenant_id':actor.tenant_id,'owner_id':actor.id,
        'source_document_id':source_id,'section_block_ids':['fixture-section'],
        'scheduled_jobs':[],'auto_redo':False}
    if history:
        (data/'narration/narration_prefs.json').write_text(json.dumps({actor.id:{
            'auto_redo':False,'updated_at':'2026-11-02T01:02:03+00:00'}}),encoding='utf-8')
        (data/'narration/narration_auto_redo.json').write_text(json.dumps([record,record]),encoding='utf-8')
    return engine, data, actor, record


def repo(engine, data):
    return NarrationAutoRepository(DocumentRepository(engine).bind(data/'narration','narration'))


def hashes(data):
    import hashlib
    return {p.relative_to(data).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
        for p in data.rglob('*') if p.is_file() and p.suffix != '.db'}


def test_readonly_import_preserves_duplicates_files_restart_and_rejects_repeat(tmp_path):
    engine, data, actor, record = fixture(tmp_path)
    try:
        before = hashes(data)
        check(engine,data)
        assert hashes(data) == before
        with engine.connect() as db:
            assert storage_mode(db) == 'json'
        assert apply(engine,data)['all_records_match']
        assert hashes(data) == before
        first = repo(engine,data)
        assert first.read_preferences(actor)['auto_redo'] is False
        assert first.read_events() == [record,record]
        with pytest.raises(TransferError):
            apply(engine,data)
        # Old JSON is deliberately changed after import: it is never re-read.
        (data/'narration/narration_prefs.json').write_text('{}',encoding='utf-8')
        (data/'narration/narration_auto_redo.json').write_text('[]',encoding='utf-8')
        assert repo(engine,data).read_preferences(actor)['auto_redo'] is False
        assert len(repo(engine,data).read_events()) == 2
    finally:
        engine.dispose()


def test_concurrent_events_and_independent_teacher_preferences_are_not_lost(tmp_path):
    engine, data, actor, record = fixture(tmp_path)
    try:
        apply(engine,data)
        repository = repo(engine,data)
        other = SimpleNamespace(id='another-member',tenant_id=actor.tenant_id)
        def write(index):
            repository.append_event({**record,'test_index':index})
            repository.write_preferences(actor if index % 2 else other,False)
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(write,range(18)))
        all_events = repository.read_events()
        assert len(all_events) == 20
        assert sorted(row['test_index'] for row in all_events[2:]) == list(range(18))
        assert repository.read_preferences(actor)['auto_redo'] is False
        assert repository.read_preferences(other)['auto_redo'] is False
        foreign = SimpleNamespace(id=actor.id,tenant_id='different-tenant')
        assert repository.read_preferences(foreign)['auto_redo'] is True
    finally:
        engine.dispose()


def test_recent_window_keeps_all_database_events_instead_of_deleting_history(tmp_path):
    engine, data, actor, record = fixture(tmp_path)
    try:
        apply(engine,data)
        repository = repo(engine,data)
        repository.append_event({**record,'latest':True})
        assert repository.read_events(limit=1) == [{**record,'latest':True}]
        with engine.connect() as db:
            rows = db.execute(select(records).where(records.c.family=='narration_auto_event')).all()
        assert len(rows) == 3
    finally:
        engine.dispose()


@pytest.mark.parametrize('kind',['invalid_json','duplicate_key','wrong_owner','wrong_source','bad_bool','bad_event'])
def test_damaged_or_mismatched_json_does_not_import_any_aux_records(tmp_path,kind):
    engine, data, actor, record = fixture(tmp_path)
    path = data/'narration/narration_prefs.json'
    try:
        if kind == 'invalid_json':
            path.write_text('{broken',encoding='utf-8')
        elif kind == 'duplicate_key':
            path.write_text('{"duplicate":{},"duplicate":{}}',encoding='utf-8')
        elif kind == 'wrong_owner':
            path.write_text('{"not-in-this-database":{"auto_redo":false}}',encoding='utf-8')
        elif kind == 'bad_bool':
            path.write_text(json.dumps({actor.id:{'auto_redo':'false'}}),encoding='utf-8')
        else:
            path = data/'narration/narration_auto_redo.json'
            path.write_text(json.dumps([{**record,'source_document_id':'src_missing'}] if kind=='wrong_source' else [{}]),encoding='utf-8')
        with pytest.raises(TransferError):
            apply(engine,data)
        with engine.connect() as db:
            assert storage_mode(db) == 'json'
    finally:
        engine.dispose()


def test_import_failure_rolls_back_without_leaking_source_records(tmp_path):
    engine, data, actor, record = fixture(tmp_path)
    def fail(connection,cursor,statement,parameters,context,many):
        if statement.startswith('INSERT INTO document_record'):
            raise RuntimeError('fixture-secret-value-must-not-leak')
    event.listen(engine,'before_cursor_execute',fail)
    try:
        with pytest.raises(TransferError) as error:
            apply(engine,data)
        assert 'fixture-secret' not in str(error.value)
        event.remove(engine,'before_cursor_execute',fail)
        with engine.connect() as db:
            assert storage_mode(db) == 'json'
        assert apply(engine,data)['all_records_match']
    finally:
        engine.dispose()


@pytest.mark.parametrize('kind',['preferences','marker'])
def test_import_source_or_marker_change_aborts_all_new_records(tmp_path,monkeypatch,kind):
    engine, data, actor, record = fixture(tmp_path)
    from app import narration_auto_transfer as migration
    original = migration.inspect_files
    calls = 0
    def changed(root):
        nonlocal calls
        calls += 1
        if calls == 2:
            path = data/('narration/narration_prefs.json' if kind=='preferences'
                         else 'narration/.document-store-id')
            path.write_text('{}' if kind=='preferences' else '0'*32,encoding='utf-8')
        return original(root)
    monkeypatch.setattr(migration,'inspect_files',changed)
    try:
        with pytest.raises(TransferError):
            migration.apply(engine,data)
        with engine.connect() as db:
            assert storage_mode(db) == 'json'
    finally:
        engine.dispose()


def test_wrong_mode_is_rejected_before_legacy_job_files_can_be_rewritten(tmp_path):
    engine, data, actor, record = fixture(tmp_path)
    from app.config import Settings
    from app.main import create_app
    try:
        apply(engine,data)
        path = data/'materials/job_must-stay-unchanged.json'
        raw = json.dumps({'job_id':'job_must-stay-unchanged','status':'running'}).encode()
        path.write_bytes(raw)
        settings = Settings(database_url=str(engine.url),document_storage='database',narration_auto_storage='json',
            qmd_storage_dir=str(data/'materials'),media_storage_dir=str(data/'media'),ocr_queue_dir=str(data/'ocr-queue'))
        with pytest.raises(ValueError):
            create_app(settings)
        assert path.read_bytes() == raw
    finally:
        engine.dispose()


def test_empty_import_has_state_and_startup_refuses_missing_or_reverted_mode(tmp_path):
    engine, data, actor, record = fixture(tmp_path,history=False)
    from app.config import Settings
    from app.main import create_app
    settings = Settings(database_url=str(engine.url),document_storage='database',generation_execution='worker',
        qmd_storage_dir=str(data/'materials'),media_storage_dir=str(data/'media'),ocr_queue_dir=str(data/'ocr-queue'),
        narration_auto_storage='database')
    try:
        with pytest.raises(ValueError):
            create_app(settings)
        apply(engine,data)
        assert repo(engine,data).read_preferences(actor)['auto_redo'] is True
        app = create_app(settings)
        app.state.engine.dispose()
        settings.narration_auto_storage='json'
        with pytest.raises(ValueError):
            create_app(settings)
    finally:
        engine.dispose()


def test_authenticated_preference_put_and_body_edit_keep_auto_redo_off(course):
    app, admin, factory, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor,source_id,ids)
    ok(instructor.put('/narration-preferences',{'auto_redo':False}))
    enable(app,app.state.settings)
    data = Path(app.state.settings.qmd_storage_dir).parent
    apply(app.state.engine,data)
    app.state.settings.narration_auto_storage='database'
    bind_for_app(app)
    before = hashes(data)
    assert ok(instructor.get('/narration-preferences'))['auto_redo'] is False
    ok(instructor.put('/narration-preferences',{'auto_redo':False}))
    _, saved = _edit_heading(instructor,source_id,ids[0])
    impact = saved['narration_impact']
    assert impact['auto_redo'] is False and not impact['scheduled_job_ids']
    assert impact['affected']
    listing = ok(instructor.get('/narration-auto-redo'))
    assert len(listing['events']) == 1 and listing['events'][0]['auto_redo'] is False
    other, _ = teacher(admin,factory,'aux-other-teacher')
    assert ok(other.get('/narration-auto-redo'))['events'] == []
    assert ok(other.get('/narration-preferences'))['auto_redo'] is True
    # Old preference and ledger files remain import-time snapshots.
    assert hashes(data).get('narration/narration_prefs.json') == before.get('narration/narration_prefs.json')
    from app.main import create_app
    restarted = create_app(app.state.settings)
    assert restarted.state.narration_auto_repository is not None
    assert restarted.state.narration_auto_repository.read_events()[0]['auto_redo'] is False
    restarted.state.engine.dispose()


def test_cli_requires_stopped_confirmation_and_hides_bad_database_url(tmp_path,monkeypatch,capsys):
    spec = importlib.util.spec_from_file_location('migrate_aux',Path(__file__).parents[2]/'tools/migrate_narration_auto.py')
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    monkeypatch.setenv('BAYES_NARRATION_AUTO_DATABASE_URL','bad-private-password')
    args = ['--data-root',str(tmp_path),'--apply']
    assert tool.main(args) == 1
    assert 'private-password' not in capsys.readouterr().out


def test_backup_restore_preserves_disabled_preference_and_rejects_json_mode(tmp_path):
    engine, data, actor, record = fixture(tmp_path)
    from app import site_archive as archive
    from app.config import Settings
    try:
        apply(engine,data)
        path = tmp_path/'backup.zip'
        archive.backup(str(engine.url),data,output=path,apply=True)
        destination = tmp_path/'restored'
        result = archive.restore(path,destination,apply=True)
        assert result['narration_auto_storage'] == 'database'
        assert archive.check_restored(path,destination)['all_checksums_match']
        restored = create_engine('sqlite:///'+(destination/'database.sqlite').as_posix())
        try:
            assert repo(restored,destination/'data').read_preferences(actor)['auto_redo'] is False
        finally:
            restored.dispose()
        settings = Settings(database_url='sqlite:///'+(destination/'database.sqlite').as_posix(),
            document_storage='database',generation_execution='worker',narration_auto_storage='json',
            qmd_storage_dir=str(destination/'data/materials'),media_storage_dir=str(destination/'data/media'),
            ocr_queue_dir=str(destination/'data/ocr-queue'))
        with pytest.raises(ValueError):
            archive.guard_startup(settings)
        settings.narration_auto_storage='database'
        archive.guard_startup(settings)
    finally:
        engine.dispose()


def test_old_v1_archive_without_narration_auto_field_still_restores_json_mode(tmp_path):
    from zipfile import ZipFile, ZIP_DEFLATED
    from app import site_archive as archive
    from test_site_archive import archive_fixture
    _, _, original, _, _ = archive_fixture(tmp_path)
    legacy = tmp_path/'old-v1.zip'
    with ZipFile(original) as source,ZipFile(legacy,'w',ZIP_DEFLATED) as target:
        for member in source.infolist():
            raw = source.read(member.filename)
            if member.filename == 'manifest.json':
                value = json.loads(raw)
                value.pop('narration_auto_storage',None)
                raw = json.dumps(value).encode()
            target.writestr(member,raw)
    destination = tmp_path/'old-restored'
    assert archive.restore(legacy,destination,apply=True)['narration_auto_storage'] == 'json'
    assert archive.check_restored(legacy,destination)['all_checksums_match']
