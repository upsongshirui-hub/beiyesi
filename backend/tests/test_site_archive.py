"""Isolated private backup/restore, data integrity and hostile archive checks."""
import asyncio
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sqlite3
import stat
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import pytest
from sqlalchemy import create_engine, event, select

from app.database_transfer import TransferError, _schema, readonly_source, source_plan
from app.document_transfer import apply as import_documents
from app import site_archive as site
from test_database_transfer import PASSWORD, sha, snapshot
from test_document_postgresql import document_fixture


def fixture(tmp_path, *, documents=False):
    path, data, actor, source = document_fixture(tmp_path)
    for name, value in {
        'media/lecture.mp4':b'fixture-video-bytes',
        'materials/outputs/labs/experiment.py':b'print(42)\n',
        'materials/outputs/site/index.html':'<h1>原课件</h1>'.encode(),
        'narration/audio/fixture.mp3':b'fixture-audio',
        'narration/narration_prefs.json':b'{"fixture":{"auto_redo":false}}',
        'narration/narration_auto_redo.json':b'[{"fixture":"old-event"}]',
    }.items():
        file = data/name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(value)
    (data/'empty-dir').mkdir()
    if documents:
        engine = create_engine('sqlite:///'+path.as_posix())
        import_documents(engine, data)
        engine.dispose()
    return path, data, actor, source


def archive_fixture(tmp_path, *, documents=False):
    path, data, actor, source = fixture(tmp_path, documents=documents)
    archive = tmp_path/'private-backup.zip'
    before = sha(path)
    site.backup('sqlite:///'+path.as_posix(), data, output=archive, apply=True)
    assert sha(path) == before
    return path, data, archive, actor, source


@pytest.mark.parametrize('documents', [False,True])
def test_sqlite_complete_backup_restore_preserves_files_history_and_login(tmp_path, documents):
    path, data, archive, _, _ = archive_fixture(tmp_path, documents=documents)
    destination = tmp_path/'restored'
    report = site.restore(archive, destination, apply=True)
    assert report['automatic_recovery_disabled'] and not report['existing_site_overwritten']
    assert site.check_restored(archive, destination)['all_checksums_match']
    for source in data.rglob('*'):
        if source.is_file() and source != path:
            assert (destination/'data'/source.relative_to(data)).read_bytes() == source.read_bytes()
    assert (destination/'data/empty-dir').is_dir()
    with sqlite3.connect(destination/'database.sqlite') as db:
        assert db.execute('SELECT seen FROM generation_worker').fetchone()[0] == 0
    # Use the same application auth boundary, with a completely separate restored DB.
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient
    with readonly_source(destination/'database.sqlite') as db:
        tenant_id = db.exec_driver_sql('SELECT id FROM tenant').scalar()
    settings = Settings(database_url='sqlite:///'+(destination/'database.sqlite').as_posix(),tenant_id=tenant_id,
        qmd_storage_dir=str(destination/'data/materials'),media_storage_dir=str(destination/'data/media'),
        ocr_queue_dir=str(destination/'data/ocr-queue'),allowed_origins=['http://testserver'],
        generation_execution='worker',document_storage='database' if documents else 'json')
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.post('/api/v1/auth/login',json={
            'login_name':'fixture.teacher','password':PASSWORD,'requested_portal':'teacher'},
            headers={'Origin':'http://testserver'})
        assert response.status_code == 200, response.text
        courses = client.get('/api/v1/teacher/published-courses')
        assert courses.status_code == 200 and '迁移课程' in courses.text
    app.state.engine.dispose()


def test_check_is_read_only_and_output_never_overwrites_or_enters_data(tmp_path):
    path, data, _, _ = fixture(tmp_path)
    before = set(tmp_path.rglob('*'))
    assert site.backup('sqlite:///'+path.as_posix(),data)['mode'] == 'check'
    assert set(tmp_path.rglob('*')) == before
    for target in [data/'recursive.zip',path]:
        with pytest.raises(TransferError):
            site.backup('sqlite:///'+path.as_posix(),data,output=target,apply=True)
    archive = tmp_path/'new.zip'
    site.backup('sqlite:///'+path.as_posix(),data,output=archive,apply=True)
    digest = sha(archive)
    with pytest.raises(TransferError):
        site.backup('sqlite:///'+path.as_posix(),data,output=archive,apply=True)
    assert sha(archive) == digest
    destination = tmp_path/'not-created'
    assert site.restore(archive,destination)['mode'] == 'restore_check'
    assert not destination.exists()
    with pytest.raises(TransferError):
        site.restore(archive,data,apply=True)


def test_wal_committed_records_are_included(tmp_path):
    path, data, _, _ = fixture(tmp_path)
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute("UPDATE tenant SET name='WAL中已提交的学校'")
        db.commit()
        assert Path(str(path)+'-wal').is_file()
        archive = tmp_path/'wal.zip'
        site.backup('sqlite:///'+path.as_posix(),data,output=archive,apply=True)
        destination = tmp_path/'wal-restored'
        site.restore(archive,destination,apply=True)
    with sqlite3.connect(destination/'database.sqlite') as db:
        assert db.execute('SELECT name FROM tenant').fetchone()[0] == 'WAL中已提交的学校'


@pytest.mark.parametrize('kind', ['bytes','database','marker','extra'])
def test_corruption_and_changed_restored_files_are_detected(tmp_path, kind):
    _, _, archive, _, _ = archive_fixture(tmp_path)
    if kind in {'bytes','database'}:
        changed = tmp_path/'damaged.zip'
        with ZipFile(archive) as source, ZipFile(changed,'w',ZIP_DEFLATED) as target:
            for member in source.infolist():
                value = source.read(member.filename)
                if member.filename == ('database.jsonl' if kind == 'database' else 'data/media/lecture.mp4'):
                    value = value.replace(b'fixture',b'changed') if kind == 'database' else b'corrupt-video'
                target.writestr(member,value)
        with pytest.raises(TransferError):
            site.restore(changed,tmp_path/'blocked',apply=True)
        assert not (tmp_path/'blocked').exists()
    else:
        destination = tmp_path/'restored'
        site.restore(archive,destination,apply=True)
        target = destination/'data/materials/word-authoring/.generation-store-id' if kind == 'marker' else destination/'data/extra.txt'
        target.write_text('unexpected',encoding='utf-8')
        with pytest.raises(TransferError):
            site.check_restored(archive,destination)


@pytest.mark.parametrize('name', ['../escape','/absolute','C:/drive','a\\b','media/x:stream',
    'media/con.txt','media/AUX','media/conin$','media/com¹','media/trailing.','media/trailing ', 'data//repeated','./relative','.'])
def test_hostile_zip_paths_are_rejected_before_destination_creation(tmp_path, name):
    archive = tmp_path/'hostile.zip'
    with ZipFile(archive,'w') as target:
        target.writestr(name,b'hostile')
    with pytest.raises(TransferError):
        site.restore(archive,tmp_path/'destination',apply=True)
    assert not (tmp_path/'destination').exists()


@pytest.mark.parametrize('kind', ['case_alias','symlink','undeclared','limit'])
def test_aliases_links_extra_entries_and_expansion_limits_are_refused(tmp_path,kind):
    _, _, archive, _, _ = archive_fixture(tmp_path)
    changed = tmp_path/'hostile.zip'
    with ZipFile(archive) as source, ZipFile(changed,'w') as target:
        for member in source.infolist():
            target.writestr(member,source.read(member.filename))
        if kind == 'case_alias':
            target.writestr('DATA/media/lecture.mp4',b'alias')
        elif kind == 'symlink':
            link = ZipInfo('link')
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK|0o777)<<16
            target.writestr(link,b'/outside')
        elif kind == 'undeclared':
            target.writestr('data/extra',b'not in manifest')
    with pytest.raises(TransferError):
        site.verify(changed,max_bytes=1 if kind == 'limit' else site.DEFAULT_MAX_BYTES)


def test_restore_failure_keeps_guard_and_rolls_back_new_sqlite(tmp_path,monkeypatch):
    _, _, archive, _, _ = archive_fixture(tmp_path)
    original = site._assert_database
    def fail(*args):
        raise RuntimeError('synthetic-private-password')
    monkeypatch.setattr(site,'_assert_database',fail)
    destination = tmp_path/'failed'
    with pytest.raises(TransferError) as error:
        site.restore(archive,destination,apply=True)
    assert 'synthetic-private' not in str(error.value)
    assert (destination/'data'/site.INCOMPLETE).is_file()
    with sqlite3.connect(destination/'database.sqlite') as db:
        assert not db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    from app.config import Settings
    from app.main import create_app
    with pytest.raises(ValueError,match='Restore incomplete'):
        create_app(Settings(qmd_storage_dir=str(destination/'data/materials')))
    monkeypatch.setattr(site,'_assert_database',original)
    with pytest.raises(TransferError):
        site.restore(archive,destination,apply=True)


def test_restored_site_disables_automatic_replay_and_refuses_wrong_configuration(tmp_path,monkeypatch):
    _, _, archive, _, _ = archive_fixture(tmp_path,documents=True)
    destination = tmp_path/'restored'
    site.restore(archive,destination,apply=True)
    from app.config import Settings
    from app.main import create_app
    settings = Settings(qmd_storage_dir=str(destination/'data/materials'),
        database_url='sqlite:///'+(destination/'database.sqlite').as_posix(),
        media_storage_dir=str(destination/'data/media'),ocr_queue_dir=str(destination/'data/ocr-queue'),
        document_storage='database',generation_execution='worker')
    site.guard_startup(settings)
    settings.document_storage = 'json'
    with pytest.raises(ValueError,match='mode'):
        create_app(settings)
    settings.document_storage = 'database'
    settings.database_url = 'sqlite:///'+(destination/'data/jinke.db').as_posix()
    with pytest.raises(ValueError,match='database'):
        create_app(settings)
    # Early recovery gate must run before reading or scheduling any legacy jobs.
    from app.generation_recovery import resume_interrupted
    app = SimpleNamespace(state=SimpleNamespace(settings=settings))
    asyncio.run(resume_interrupted(app))
    assert app.state.recovery_workers == set()


def test_cli_confirmation_and_secret_errors_are_safe(tmp_path,monkeypatch,capsys):
    spec = importlib.util.spec_from_file_location('site_backup',Path(__file__).parents[2]/'tools/site_backup.py')
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    path, data, _, _ = fixture(tmp_path)
    monkeypatch.setenv('BAYES_BACKUP_DATABASE_URL','not-a-url-secret-password')
    args = ['backup','--data-root',str(data)]
    assert tool.main(args) == 1
    assert 'secret-password' not in capsys.readouterr().out
    assert tool.main([*args,'--apply']) == 1
    assert '--confirm-stopped' in capsys.readouterr().out
    monkeypatch.setenv('BAYES_BACKUP_DATABASE_URL','sqlite:///'+path.as_posix())
    assert tool.main(args) == 0
    assert json.loads(capsys.readouterr().out)['mode'] == 'check'


@pytest.mark.parametrize('kind', ['media','ocr','nested_material','wrong_material','missing_guard','broken_guard'])
def test_restored_directory_and_guard_misconfiguration_is_blocked(tmp_path,kind):
    _, _, archive, _, _ = archive_fixture(tmp_path)
    destination = tmp_path/'restored'
    site.restore(archive,destination,apply=True)
    from app.config import Settings
    settings = Settings(qmd_storage_dir=str(destination/'data/materials'),
        database_url='sqlite:///'+(destination/'database.sqlite').as_posix(),generation_execution='worker',
        media_storage_dir=str(destination/'data/media'),ocr_queue_dir=str(destination/'data/ocr-queue'))
    if kind == 'media':
        settings.media_storage_dir = str(tmp_path/'old-site/media')
    elif kind == 'ocr':
        settings.ocr_queue_dir = str(tmp_path/'old-site/ocr')
    elif kind == 'nested_material':
        settings.qmd_storage_dir = str(destination/'data/materials/nested')
    elif kind == 'wrong_material':
        settings.qmd_storage_dir = str(tmp_path/'old-site/materials')
    elif kind == 'missing_guard':
        (destination/'data'/site.REVIEW).unlink()
        with pytest.raises(TransferError):
            site.check_restored(archive,destination)
        return
    else:
        (destination/'data'/site.REVIEW).write_text('{broken',encoding='utf-8')
    with pytest.raises(ValueError):
        site.guard_startup(settings)


def test_source_symlink_is_refused_without_entering_it(tmp_path):
    path, data, _, _ = fixture(tmp_path)
    outside = tmp_path/'outside'
    outside.mkdir()
    (outside/'private.txt').write_text('must-not-follow')
    try:
        (data/'linked').symlink_to(outside,target_is_directory=True)
    except OSError:
        pytest.skip('Current Windows account cannot create symlinks')
    with pytest.raises(TransferError):
        site.backup('sqlite:///'+path.as_posix(),data,output=tmp_path/'refused.zip',apply=True)
    assert not (tmp_path/'refused.zip').exists()


def test_legacy_embedded_site_without_queue_tables_restores_with_original_mode(tmp_path):
    path, data, _ = snapshot(tmp_path,queue=False)
    (data/'materials').mkdir()
    archive = tmp_path/'legacy.zip'
    site.backup('sqlite:///'+path.as_posix(),data,output=archive,apply=True)
    destination = tmp_path/'restored'
    result = site.restore(archive,destination,apply=True)
    assert result['generation_execution'] == 'embedded' and result['document_storage'] == 'json'
    assert site.check_restored(archive,destination)['all_checksums_match']
    from app.config import Settings
    from app.main import create_app
    app = create_app(Settings(database_url='sqlite:///'+(destination/'database.sqlite').as_posix(),
        generation_execution='embedded',qmd_storage_dir=str(destination/'data/materials'),
        media_storage_dir=str(destination/'data/media'),ocr_queue_dir=str(destination/'data/ocr-queue')))
    app.state.engine.dispose()
