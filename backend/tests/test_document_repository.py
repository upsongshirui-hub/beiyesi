"""Synthetic metadata, authenticated routes and conflicts; no paid providers."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
from threading import Barrier
from types import SimpleNamespace

import pytest
from sqlalchemy import event, select

from app.core import AppError
from app.document_repository import (DocumentRepository, Record, copy_record, identity,
                                     metadata, narration_store_for, records, stores)
from app.document_transfer import apply, check
from app.database_transfer import TransferError
from app.qmd import QmdStore
from app.narration_store import NarrationStore
from test_m1 import ORIGIN, PREFIX, ok, setup, teacher
from test_narration import course, _generate, FakeGPT, FakeTTS
from test_qmd_api import sample_docx, workflow


def enable(app, settings):
    root = Path(settings.qmd_storage_dir).parent
    report = apply(app.state.engine, root)
    settings.document_storage = 'database'
    app.state.document_repository = DocumentRepository(app.state.engine)
    app.state.qmd_store = QmdStore(settings.qmd_storage_dir,
        collection=app.state.document_repository.bind(settings.qmd_storage_dir, 'materials'))
    app.state.narration_store = None
    narration_store_for(app)
    return report


def upload(instructor):
    data = ok(instructor.write('/source-documents/uploads', files={'file':(
        'fixture.docx', sample_docx(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')}))
    source_id = data['source_document_id']
    ok(instructor.write(f'/source-document-versions/{source_id}/confirm-outline', {
        'chapter_ids':[r['id'] for r in data['parse_result']['chapters']], 'include_full_text':True,
        'course_title':'隔离课程', 'chapter_title':'时间序列', 'audience':'本科生', 'learning_objectives':['理解预测']}))
    return source_id


def actor_of(item):
    return SimpleNamespace(id=item['owner_id'], tenant_id=item['tenant_id'])


def files(root):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file() and not p.name.endswith(('.db', '-wal', '-shm'))}


def test_import_preserves_files_and_revisions_restart_relocation(course, tmp_path):
    app, _, _, instructor, source_id = course
    settings = app.state.settings
    item = app.state.qmd_store.get(source_id)
    section = ok(instructor.get(f'/source-documents/{source_id}/narration-sections'))['items'][0]['section_block_id']
    entry = _generate(instructor, source_id, section)
    narration_id = entry['narration']['narration_id']
    root = Path(settings.qmd_storage_dir).parent
    before = files(root)
    readonly = check(app.state.engine, root)
    assert readonly['records'] == {'source':1, 'revision':2, 'narration':1}
    assert files(root) == before and not identity(root/'materials')
    report = enable(app, settings)
    assert report['all_records_match']
    assert all(files(root)[path] == digest for path, digest in before.items())
    repo = app.state.document_repository
    with pytest.raises(TransferError, match='已入库'):
        apply(app.state.engine, root)
    moved = tmp_path/'moved-data'
    shutil.copytree(root/'materials', moved/'materials')
    shutil.copytree(root/'narration', moved/'narration')
    relocated = QmdStore(moved/'materials', collection=repo.bind(moved/'materials', 'materials'), load_jobs=False)
    current = relocated.get(source_id)
    assert current['path'] == str(moved/'materials'/f'{source_id}.source')
    assert current['head_revision_id'] == item['head_revision_id']
    assert len(relocated.revisions(current)) == 2
    ns = NarrationStore(moved/'narration', collection=repo.bind(moved/'narration', 'narration'), load_jobs=False)
    assert ns.get(narration_id, actor_of(item))['scenes']
    assert ns.find(actor_of(item), source_id, section)['id'] == narration_id


def test_sqlite_authenticated_upload_confirm_edit_rollback_delete_restore(setup):
    app, settings, admin, factory = setup
    enable(app, settings)
    instructor, _ = teacher(admin, factory)
    source_id = upload(instructor)
    store = app.state.qmd_store
    current = store.get(source_id)
    store.put_qmd(source_id, current['confirmed_qmd'], current['head_revision_id'])
    view = ok(instructor.get(f'/source-documents/{source_id}'))
    old_head = view['head_revision_id']
    blocks = deepcopy(view['blocks'])
    paragraph = next(b for b in blocks if b['block_type'] == 'paragraph')
    paragraph['content'] = '教师通过接口保存的新正文'
    changed = ok(instructor.write(f"/chapters/{view['chapter_id']}/revisions", {
        'blocks':blocks, 'expected_head_revision_id':old_head}))
    stale = instructor.write(f"/chapters/{view['chapter_id']}/revisions", {
        'blocks':blocks, 'expected_head_revision_id':old_head})
    assert stale.status_code == 409
    rolled = ok(instructor.write(f'/source-documents/{source_id}/rollback', {
        'expected_head_revision_id':changed['revision_id'], 'revision_id':old_head}))
    assert rolled['head_revision_id'] != old_head
    response = instructor.http.delete(PREFIX+f'/source-documents/{source_id}', headers={
        'Origin':ORIGIN, 'X-CSRF-Token':instructor.csrf})
    assert response.status_code == 200, response.text
    assert instructor.get(f'/source-documents/{source_id}').status_code == 404
    ok(instructor.write(f'/source-documents/{source_id}/restore'))
    assert len(ok(instructor.get(f'/source-documents/{source_id}/revisions'))['items']) == 4
    # JSON was not the write target; all newly created metadata lives in DB.
    assert not list(Path(settings.qmd_storage_dir).glob('src_*.json'))
    assert not list(Path(settings.qmd_storage_dir).glob('rev_*.json'))
    from app.main import create_app
    restarted = create_app(settings)
    assert restarted.state.qmd_store.get(source_id)['head_revision_id'] == rolled['head_revision_id']
    restarted.state.engine.dispose()


def test_concurrent_source_updates_and_immutable_revision_transaction(course, monkeypatch):
    app, _, _, _, source_id = course
    enable(app, app.state.settings)
    store = app.state.qmd_store
    a, b = store.get(source_id), store.get(source_id)
    gate = Barrier(2)
    def save(value):
        gate.wait()
        value['state'] = 'winner'
        try:
            store.persist(value)
            return 'saved'
        except AppError as e:
            return e.code
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(save, [a,b])) == ['DOCUMENT_CONFLICT','saved']
    item = store.get(source_id)
    before_head = item['head_revision_id']
    before_count = len(store.collection.list('revision'))
    original = store.collection._save
    def fail_source(db, family, key, value):
        if family == 'source':
            raise RuntimeError('synthetic storage failure')
        return original(db, family, key, value)
    monkeypatch.setattr(store.collection, '_save', fail_source)
    with pytest.raises(RuntimeError):
        store.new_revision(item, 'fixture')
    assert item['head_revision_id'] == before_head
    assert store.get(source_id)['head_revision_id'] == before_head
    assert len(store.collection.list('revision')) == before_count
    monkeypatch.setattr(store.collection, '_save', original)
    candidate = copy_record(item)
    store.new_revision(candidate, 'fixture')
    with pytest.raises(AppError):
        store.new_revision(item, 'stale')
    assert len(store.collection.list('revision')) == before_count+1


def test_narration_authenticated_generation_edit_confirm_publish_delete_no_resurrection(course):
    app, _, _, instructor, source_id = course
    enable(app, app.state.settings)
    section = ok(instructor.get(f'/source-documents/{source_id}/narration-sections'))['items'][0]['section_block_id']
    entry = _generate(instructor, source_id, section)
    narration_id = entry['narration']['narration_id']
    raw = ok(instructor.get(f'/narrations/{narration_id}'))['narration']
    assert 'version' not in raw and '_db_version' not in raw
    ok(instructor.write(f'/narrations/{narration_id}/scenes/{raw["scenes"][0]["id"]}/rewrite', {
        'instruction':'保留事实，修改讲法'}))
    ok(instructor.write(f'/narrations/{narration_id}/dub'))
    ok(instructor.write(f'/narrations/{narration_id}/confirm'))
    from app.course_publication import _narration_records
    from app.audit_pack import _narration_block
    item = app.state.qmd_store.get(source_id)
    actor = actor_of(item)
    request = SimpleNamespace(app=app)
    assert _narration_records(request, actor, source_id)[0]['id'] == narration_id
    assert _narration_block(request, actor, source_id, item)
    ok(instructor.write(f'/source-documents/{source_id}/publish', {'public':True}))
    store = app.state.narration_store
    old = store.get(narration_id, actor)
    response = instructor.http.delete(PREFIX+f'/narrations/{narration_id}', headers={
        'Origin':ORIGIN, 'X-CSRF-Token':instructor.csrf})
    assert response.status_code == 200, response.text
    for stale in (old, dict(old)):
        with pytest.raises(AppError, match='内容已更新或删除'):
            store.save(stale)
    assert store.find(actor, source_id, section) is None
    assert list(store.audio_dir.glob('*.mp3')), 'audio cache must be retained'


@pytest.mark.parametrize('problem', ['bad_json','duplicate_key','missing_revision','wrong_owner','changed_raw','active_job','generating'])
def test_import_rejects_invalid_or_active_data_without_partial_import(course, problem):
    app, _, _, _, source_id = course
    root = Path(app.state.settings.qmd_storage_dir).parent
    path = root/'materials'/f'{source_id}.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    if problem == 'bad_json':
        path.write_text('{invalid', encoding='utf-8')
    elif problem == 'duplicate_key':
        path.write_text('{"owner_id":"one","owner_id":"two"}', encoding='utf-8')
    elif problem == 'missing_revision':
        (root/'materials'/f'{data["head_revision_id"]}.json').unlink()
    elif problem == 'wrong_owner':
        data['owner_id'] = 'unknown-account'
        path.write_text(json.dumps(data), encoding='utf-8')
    elif problem == 'changed_raw':
        (root/'materials'/f'{source_id}.source').write_bytes(b'corrupted')
    elif problem == 'active_job':
        (root/'materials'/'job_fixture.json').write_text('{"job_id":"job_fixture","status":"running"}', encoding='utf-8')
    else:
        nar = root/'narration'/'nar_fixture.json'
        nar.write_text(json.dumps({'id':'nar_fixture','tenant_id':data['tenant_id'],'owner_id':data['owner_id'],
            'source_document_id':source_id,'section_block_id':'block','scenes':[],'status':'generating'}), encoding='utf-8')
    before = files(root)
    with pytest.raises(TransferError):
        apply(app.state.engine, root)
    assert files(root) == before
    from sqlalchemy import inspect
    assert not set(metadata.tables) & set(inspect(app.state.engine).get_table_names())


def test_wrong_database_or_missing_marker_fails_closed(setup, tmp_path):
    app, settings, _, _ = setup
    enable(app, settings)
    repo = app.state.document_repository
    with pytest.raises(ValueError):
        repo.bind(tmp_path/'uninitialized', 'materials')
    (Path(settings.qmd_storage_dir)/'.document-store-id').write_text('a'*32, encoding='ascii')
    with pytest.raises(ValueError):
        repo.bind(settings.qmd_storage_dir, 'materials')


def test_post_import_stale_json_cannot_restore_deleted_narration(course):
    app, _, _, instructor, source_id = course
    section = ok(instructor.get(f'/source-documents/{source_id}/narration-sections'))['items'][0]['section_block_id']
    narration_id = _generate(instructor, source_id, section)['narration']['narration_id']
    enable(app, app.state.settings)
    store = app.state.narration_store
    actor = actor_of(app.state.qmd_store.get(source_id))
    store.delete(store.get(narration_id, actor))
    assert (store.storage_dir/f'{narration_id}.json').is_file()
    reloaded = NarrationStore(store.storage_dir, collection=store.collection, load_jobs=False)
    with pytest.raises(AppError):
        reloaded.get(narration_id, actor)
    with pytest.raises(TransferError):
        apply(app.state.engine, store.storage_dir.parent)


def test_failed_publication_rolls_back_idempotency_and_same_key_can_retry(course, tmp_path):
    app, _, _, instructor, source_id = course
    enable(app, app.state.settings)
    rule = tmp_path/'rules.json'
    rule.write_text(json.dumps({'blocked_words':['移动平均']}), encoding='utf-8')
    app.state.settings.content_review_rules_path = str(rule)
    key = 'document-fixture-publish-key'
    blocked = instructor.write(f'/source-documents/{source_id}/publish', {'public':True}, key=key)
    assert blocked.status_code == 422 and blocked.json()['code'] == 'CONTENT_REVIEW_FAILED'
    app.state.settings.content_review_rules_path = None
    ok(instructor.write(f'/source-documents/{source_id}/publish', {'public':True}, key=key))


def test_legacy_dry_run_reads_database_revision_and_saves_current_token(setup):
    app, settings, admin, factory = setup
    enable(app, settings)
    instructor, _ = teacher(admin, factory)
    source_id = upload(instructor)
    job = ok(instructor.write('/generation-jobs', {
        'source_document_id':source_id, 'operation':'word_to_qmd', 'dry_run':True}), (202,))
    result = ok(instructor.get(f'/generation-jobs/{job["job_id"]}/result'))
    assert result['blocks'] and result['head_revision_id'] == app.state.qmd_store.get(source_id)['head_revision_id']


def test_word_delivery_registration_uses_database_head(workflow):
    from test_word_course_bridge import completed, prepare
    app, client, source_id, _, job, _ = completed(workflow)
    enable(app, app.state.settings)
    result = prepare(client, job)
    assert result.status_code == 200, result.text
    item = app.state.qmd_store.get(source_id)
    assert item['word_authoring_delivery']['job_id'] == job['job_id']
    assert app.state.qmd_store.revisions(item)[0]['kind'] == 'word_authoring_registered'


def test_migration_cli_is_read_only_by_default_and_requires_stopped_confirmation(setup, monkeypatch, capsys):
    import importlib.util
    app, settings, _, _ = setup
    spec = importlib.util.spec_from_file_location('migrate_documents', Path(__file__).parents[2]/'tools/migrate_documents.py')
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    monkeypatch.setenv('BAYES_DOCUMENT_DATABASE_URL', settings.database_url)
    root = Path(settings.qmd_storage_dir).parent
    before = files(root)
    assert tool.main(['--data-root', str(root)]) == 0
    assert json.loads(capsys.readouterr().out)['mode'] == 'check'
    assert files(root) == before and not identity(root/'materials')
    assert tool.main(['--data-root', str(root), '--apply']) == 1
    assert '--confirm-stopped' in capsys.readouterr().out
    assert not identity(root/'materials')
    assert tool.main(['--data-root', str(root), '--apply', '--confirm-stopped']) == 0
    assert json.loads(capsys.readouterr().out)['all_records_match']


def test_worker_refreshes_database_material_without_loading_legacy_jobs(course):
    from app.generation_worker import GenerationWorker
    app, _, _, _, source_id = course
    enable(app, app.state.settings)
    item = app.state.qmd_store.get(source_id)
    item['state'] = 'fresh-database-only'
    app.state.qmd_store.persist(item)
    jobpath = Path(app.state.settings.qmd_storage_dir)/'job_untouched.json'
    jobpath.write_text('{"job_id":"job_untouched","status":"running"}', encoding='utf-8')
    before = jobpath.read_bytes()
    worker = object.__new__(GenerationWorker)
    worker.app = app
    worker.validate({'family':'video','root':str(jobpath.parent),'job':{
        'job_id':'vjob_fixture','kind':'remote_video','owner_id':item['owner_id'],
        'tenant_id':item['tenant_id'],'source_document_id':source_id}})
    assert app.state.qmd_store.get(source_id)['state'] == 'fresh-database-only'
    assert not app.state.qmd_store._jobs and jobpath.read_bytes() == before


@pytest.mark.parametrize('problem', ['wrong_document_volume','generating_without_job'])
def test_database_transfer_checks_document_volume_and_active_records(tmp_path, problem):
    from test_document_postgresql import document_fixture
    from app.database_transfer import readonly_source, source_plan
    from sqlalchemy import create_engine
    path, root, _, _ = document_fixture(tmp_path)
    engine = create_engine('sqlite:///'+path.as_posix())
    apply(engine, root)
    if problem == 'wrong_document_volume':
        (root/'narration'/'.document-store-id').write_text('e'*32, encoding='ascii')
    else:
        with engine.begin() as db:
            db.execute(records.update().where(records.c.family == 'narration').values(payload={
                'id':'nar_fixture', 'status':'generating'}))
    engine.dispose()
    with readonly_source(path) as db, pytest.raises(TransferError):
        source_plan(db, root)
