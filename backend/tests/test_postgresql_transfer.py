"""Real PostgreSQL acceptance, opt-in and disposable databases only."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import JSON, create_engine, inspect, select
from sqlalchemy.engine import make_url

from app.database_transfer import TransferError, _schema, readonly_source, transfer
from test_database_transfer import PASSWORD, snapshot

pytestmark = pytest.mark.skipif(not os.getenv('BAYES_TEST_POSTGRES_URL'),reason='Explicit local disposable PostgreSQL required')


@pytest.fixture
def postgres():
    url=make_url(os.environ['BAYES_TEST_POSTGRES_URL'])
    assert url.get_backend_name()=='postgresql' and url.database=='bayes_acceptance_control'
    host=url.host or url.query.get('host','')
    assert host in {'127.0.0.1','localhost','::1'} or host.startswith('/')
    admin=create_engine(url,isolation_level='AUTOCOMMIT',hide_parameters=True)
    database='bayes_acceptance_'+uuid4().hex
    with admin.connect() as db:
        db.exec_driver_sql('CREATE DATABASE '+database)
    engine=create_engine(url.set(database=database),hide_parameters=True)
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as db:
            db.exec_driver_sql('DROP DATABASE '+database+' WITH (FORCE)')
        admin.dispose()


def test_real_postgresql_full_snapshot_roundtrip_and_repeated_transfer_refusal(tmp_path,postgres):
    path,data,_=snapshot(tmp_path)
    with readonly_source(path) as db:
        expected_tables = set(inspect(db).get_table_names())
        report=transfer(db,postgres,data)
        assert report['all_table_signatures_match']
        assert set(report['tables']) == expected_tables
    assert set(inspect(postgres).get_table_names()) == expected_tables
    with readonly_source(path) as db,pytest.raises(TransferError,match='空'):
        transfer(db,postgres,data)


def test_real_postgresql_rollback_on_insert_failure(tmp_path,postgres,monkeypatch):
    from sqlalchemy import event
    path,data,_=snapshot(tmp_path)
    def fail_midway(connection,cursor,statement,parameters,context,many):
        if statement.startswith('INSERT INTO published_course'):
            raise RuntimeError('private-password-and-lesson-must-never-appear')
    event.listen(postgres,'before_cursor_execute',fail_midway)
    with readonly_source(path) as db,pytest.raises(TransferError) as error:
        transfer(db,postgres,data)
    assert 'private-password' not in str(error.value)
    with postgres.connect() as db:
        assert inspect(db).get_table_names()==[]


def test_real_postgresql_preserves_sql_null_json_null_utc_and_password(tmp_path,postgres):
    path,data,rows=snapshot(tmp_path)
    engine=create_engine('sqlite:///'+path.as_posix())
    with engine.begin() as db:
        metadata=_schema(db)
        db.exec_driver_sql('UPDATE idempotency_record SET response_json=NULL')
        other=dict(rows['idempotency_record'],id=str(uuid4()),key='second-key',response_json=JSON.NULL)
        db.execute(metadata.tables['idempotency_record'].insert().values(**other))
        # A genuine source-side collation difference must not change the data signature.
        db.exec_driver_sql('ALTER TABLE generation_worker RENAME TO old_worker')
        db.exec_driver_sql('CREATE TABLE generation_worker (worker_id VARCHAR(200) COLLATE NOCASE PRIMARY KEY NOT NULL, seen FLOAT NOT NULL)')
        db.exec_driver_sql('INSERT INTO generation_worker SELECT * FROM old_worker')
        db.exec_driver_sql('DROP TABLE old_worker')
        worker=metadata.tables['generation_worker']
        for identifier in ['Z','a','中文','Á']:
            db.execute(worker.insert().values(worker_id=identifier,seen=9000000.))
    engine.dispose()
    with readonly_source(path) as db:
        report=transfer(db,postgres,data)
        assert report['all_table_signatures_match']
    with postgres.connect() as db:
        metadata=_schema(db)
        table=metadata.tables['idempotency_record']
        flags=dict(db.execute(select(table.c.key,table.c.response_json.is_(None))).all())
        assert flags[rows['idempotency_record']['key']] is True and flags['second-key'] is False
        account=db.execute(select(metadata.tables['user_account'])).mappings().one()
        assert account['password_hash']==rows['user_account']['password_hash'] and account['must_set_password'] is False
        assert account['created_at'].astimezone(timezone.utc)==rows['user_account']['created_at']
        assert db.execute(select(metadata.tables['generation_worker'].c.seen)).scalar()==0


def test_real_postgresql_nonempty_other_schema_is_refused(tmp_path,postgres):
    path,data,_=snapshot(tmp_path)
    with postgres.begin() as db:
        db.exec_driver_sql('CREATE SCHEMA existing_private')
        db.exec_driver_sql('CREATE TABLE existing_private.history (id INTEGER PRIMARY KEY)')
    with readonly_source(path) as db,pytest.raises(TransferError,match='空'):
        transfer(db,postgres,data)
    with postgres.connect() as db:
        assert inspect(db).get_table_names()==[]
        assert inspect(db).get_table_names(schema='existing_private')==['history']


def test_real_postgresql_migrated_teacher_student_login_and_published_read(tmp_path,postgres):
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.main import create_app
    path,data,rows=snapshot(tmp_path)
    engine=create_engine('sqlite:///'+path.as_posix())
    with engine.begin() as db:
        metadata=_schema(db)
        user=dict(rows['user_account'],id=str(uuid4()),login_name='fixture.student')
        member=dict(rows['tenant_member'],id=str(uuid4()),user_id=user['id'],role='student',student_number='s001')
        db.execute(metadata.tables['user_account'].insert().values(**user))
        db.execute(metadata.tables['tenant_member'].insert().values(**member))
    engine.dispose()
    with readonly_source(path) as db:
        transfer(db,postgres,data)
    settings=Settings(database_url=postgres.url.render_as_string(hide_password=False),tenant_id=rows['tenant']['id'],
                      generation_execution='worker',qmd_storage_dir=str(data/'materials'),
                      media_storage_dir=str(data/'media'),ocr_queue_dir=str(data/'ocr'),allowed_origins=['http://testserver'])
    app=create_app(settings)
    try:
        for role in ['teacher','student']:
            client=TestClient(app)
            response=client.post('/api/v1/auth/login',json={'login_name':'fixture.'+role,'password':PASSWORD,
                                  'requested_portal':role},headers={'Origin':'http://testserver'})
            assert response.status_code==200,response.text
            assert client.get('/api/v1/auth/me').json()['role']==role
            if role=='teacher':
                assert client.get('/api/v1/teacher/published-courses').status_code==200
            else:
                content=client.get('/api/v1/courses/fixture-course/content?scene=gongkai&version=v1')
                assert content.status_code==200,content.text
                assert content.json()['sections'][0]['blocks'][0]['text']=='原教案正文'
            client.close()
    finally:
        app.state.engine.dispose()


def test_real_postgresql_concurrent_claim_control_and_stale_lease(tmp_path,postgres):
    from app.generation_queue import JobRepository, LeaseLost, lease_context
    path,data,_=snapshot(tmp_path)
    with readonly_source(path) as db:
        transfer(db,postgres,data)
    root=data/'materials/word-authoring'
    clock=[1000.]
    repo=JobRepository(postgres,clock=lambda:clock[0],initialize=False)
    job={'job_id':'wa_new','owner_id':'teacher','tenant_id':'school','source_document_id':'source',
         'status':'queued'}
    repo.save('word',root,job)
    repo.enqueue(job['job_id'])
    barrier=Barrier(2)
    def claim(number):
        barrier.wait()
        return repo.claim('worker-'+str(number),[root],lease_seconds=60)
    with ThreadPoolExecutor(max_workers=2) as executor:
        claims=list(executor.map(claim,[1,2]))
    assert sum(value is not None for value in claims)==1
    current=next(value for value in claims if value)
    repo.control(job['job_id'],'pause')
    token=lease_context.set((job['job_id'],current['token']))
    try:
        work=current['job']
        work['status']='running'
        repo.save('word',root,work)
        assert repo.get(job['job_id'])['pause_requested']
        clock[0]=1061.
        assert repo.reap_expired()==1
        with pytest.raises(LeaseLost):
            repo.save('word',root,work)
    finally:
        lease_context.reset(token)
    assert repo.get(job['job_id'])['execution_unconfirmed']
