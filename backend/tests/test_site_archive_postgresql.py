"""Opt-in real PostgreSQL source snapshots and empty-target archive restores."""
import os
from pathlib import Path

import pytest
from sqlalchemy import inspect

from app.database_transfer import TransferError, readonly_source
from app import site_archive as site
from test_postgresql_transfer import postgres
from test_site_archive import archive_fixture

pytestmark = pytest.mark.skipif(not os.getenv('BAYES_TEST_POSTGRES_URL'),
                               reason='Explicit local disposable PostgreSQL required')


def test_real_postgresql_restore_backup_and_sqlite_roundtrip(tmp_path,postgres):
    path, data, archive, _, _ = archive_fixture(tmp_path,documents=True)
    with readonly_source(path) as db:
        expected_tables = set(inspect(db).get_table_names())
    url = postgres.url.render_as_string(hide_password=False)
    destination = tmp_path/'postgres-restored'
    assert site.restore(archive,destination,target_url=url)['mode'] == 'restore_check'
    assert not destination.exists()
    site.restore(archive,destination,target_url=url,apply=True)
    assert site.check_restored(archive,destination,target_url=url)['all_checksums_match']
    assert set(inspect(postgres).get_table_names()) == expected_tables
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient
    from test_database_transfer import PASSWORD
    with postgres.connect() as db:
        tenant_id = db.exec_driver_sql('SELECT id FROM tenant').scalar()
    app = create_app(Settings(database_url=url,tenant_id=tenant_id,generation_execution='worker',
        document_storage='database',qmd_storage_dir=str(destination/'data/materials'),
        media_storage_dir=str(destination/'data/media'),ocr_queue_dir=str(destination/'data/ocr-queue'),
        allowed_origins=['http://testserver']))
    with TestClient(app) as client:
        login = client.post('/api/v1/auth/login',json={
            'login_name':'fixture.teacher','password':PASSWORD,'requested_portal':'teacher'},
            headers={'Origin':'http://testserver'})
        assert login.status_code == 200,login.text
        assert client.get('/api/v1/teacher/published-courses').status_code == 200
    app.state.engine.dispose()
    again = tmp_path/'from-postgres.zip'
    result = site.backup(url,destination/'data',output=again,apply=True)
    assert result['source_database'] == 'postgresql' and result['source_read_only']
    sqlite_destination = tmp_path/'back-to-sqlite'
    site.restore(again,sqlite_destination,apply=True)
    assert site.check_restored(again,sqlite_destination)['all_checksums_match']
    for path in data.rglob('*'):
        if path.is_file() and path.suffix != '.db':
            assert (sqlite_destination/'data'/path.relative_to(data)).read_bytes() == path.read_bytes()


def test_real_postgresql_nonempty_target_is_refused(tmp_path,postgres):
    _, _, archive, _, _ = archive_fixture(tmp_path)
    with postgres.begin() as db:
        db.exec_driver_sql('CREATE SCHEMA occupied')
        db.exec_driver_sql('CREATE TABLE occupied.private_history (id INTEGER PRIMARY KEY)')
        db.exec_driver_sql('INSERT INTO occupied.private_history VALUES (42)')
    url = postgres.url.render_as_string(hide_password=False)
    with pytest.raises(TransferError):
        site.restore(archive,tmp_path/'refused',target_url=url,apply=True)
    with postgres.connect() as db:
        assert db.exec_driver_sql('SELECT id FROM occupied.private_history').scalar() == 42
    assert not inspect(postgres).get_table_names()


def test_real_postgresql_failure_rolls_back_and_keeps_restore_closed(tmp_path,postgres,monkeypatch):
    _, _, archive, _, _ = archive_fixture(tmp_path)
    url = postgres.url.render_as_string(hide_password=False)
    def fail(*args):
        raise RuntimeError('private-fixture-password-and-record')
    monkeypatch.setattr(site,'_assert_database',fail)
    destination = tmp_path/'failed'
    with pytest.raises(TransferError) as error:
        site.restore(archive,destination,target_url=url,apply=True)
    assert 'private-fixture' not in str(error.value)
    assert not inspect(postgres).get_table_names()
    assert (destination/'data'/site.INCOMPLETE).is_file()
