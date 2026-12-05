"""Synthetic read-only snapshots and migration preflight; no production data."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, String, create_engine, select

from app.database_transfer import TransferError, _schema, readonly_source, source_plan, upgrade
from app.generation_queue import metadata as queue_metadata, storage_identity


PASSWORD = 'MigrationFixture123'
LESSON = {'course':{'id':'fixture-course','title':'迁移课程','subject':'统计学','scenes':['gongkai'],
                    'sceneLabels':{'gongkai':'公开'},'version':'v1'},
          'sections':[{'id':'s1','title':'第一节','blocks':[{'id':'b1','text':'原教案正文'}]}],
          'interactive':{'blocks':[], 'resources':[]}}


def snapshot(tmp_path, *, queue=True):
    data = tmp_path/'data'
    data.mkdir()
    path = data/'fixture.db'
    engine = create_engine('sqlite:///'+path.as_posix())
    rows = {}
    with engine.begin() as db:
        upgrade(db)
        if queue:
            queue_metadata.create_all(db)
        metadata = _schema(db)
        statuses = {'tenant':'active','user_account':'active','tenant_member':'active',
                    'classroom':'active','classroom_join_request':'approved','classroom_member':'active',
                    'published_course':'published','learning_attempt':'submitted',
                    'discussion_topic':'open','discussion_reply':'visible',
                    'practice_assignment':'active','practice_attempt':'finished',
                    'site_feedback':'new','student_work':'approved','student_work_comment':'visible'}
        for table in metadata.sorted_tables:
            if table.name == 'alembic_version':
                continue
            row = {}
            for column in table.c:
                kind = column.type
                if column.nullable:
                    value = None
                elif isinstance(kind, JSON):
                    value = {'中文':'原文','null':None,'large':2**60,'float':1.25}
                elif isinstance(kind, DateTime):
                    value = datetime(2026,10,20,1,2,3,123456,tzinfo=timezone.utc)
                elif isinstance(kind, Boolean):
                    value = False
                elif isinstance(kind, Integer):
                    value = 1
                elif isinstance(kind, Float):
                    value = 123456.5
                elif column.name == 'id':
                    value = str(uuid4())
                elif column.name == 'status':
                    value = statuses.get(table.name,'fixture')
                elif column.name == 'role':
                    value = 'teacher'
                else:
                    value = ('fixture-'+column.name)[:getattr(kind,'length',None)]
                row[column.name] = value
            for constraint in table.foreign_key_constraints:
                for element in constraint.elements:
                    row[element.parent.name] = rows[element.column.table.name][element.column.name]
            if table.name == 'user_account':
                from app.security import hash_password
                row.update(login_name='fixture.teacher',password_hash=hash_password(PASSWORD),must_set_password=False)
            elif table.name == 'tenant_member':
                row['school_name'] = '合成学校'
            elif table.name in {'published_course','published_release'}:
                row.update(lesson_json=LESSON,version='v1')
                if table.name == 'published_course':
                    row.update(course_id='fixture-course',used_versions_json=['v1'])
            elif table.name == 'reading_progress':
                row.update(completed_json=['s1'],resume='b1',scene='gongkai',version='v1')
            elif table.name == 'academy_asset':
                row['kind'] = 'pdf'
            elif table.name == 'site_feedback':
                row['kind'] = 'feedback'
            elif table.name == 'student_work':
                row['file_kind'] = 'html'
            elif table.name == 'student_work_reaction':
                row['kind'] = 'like'
            elif table.name == 'student_work_comment':
                row['author_role'] = 'visitor'
            elif table.name == 'generation_task':
                root = data/'materials/word-authoring'
                row.update(job_id='wa_fixture',family='word',root=storage_identity(root,create=True),state='done',
                           payload={'job_id':'wa_fixture','status':'succeeded','summary':'原有成果'},
                           event_seq=1,version=3)
            elif table.name == 'generation_event':
                row.update(job_id='wa_fixture',seq=1,payload={'seq':1,'message':'原有事件'})
            elif table.name == 'generation_worker':
                row.update(worker_id='old-worker',seen=9999999999.)
            db.execute(table.insert().values(**row))
            rows[table.name] = row
    engine.dispose()
    return path, data, rows


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_read_only_full_schema_plan_includes_all_history_and_queue(tmp_path):
    path, data, rows = snapshot(tmp_path)
    before = sha(path)
    with readonly_source(path) as db:
        metadata, report = source_plan(db,data)
        assert set(metadata.tables) == set(report['tables']) == rows.keys() | {'alembic_version'}
        assert {'academy_shelf', 'practice_attempt', 'site_feedback', 'student_work_file',
                'student_work_reaction', 'student_work_comment'} <= report['tables'].keys()
        assert report['include_generation_tables']
        assert all(item['rows'] == 1 for item in report['tables'].values())
        assert 'school_name' in metadata.tables['tenant_member'].c
        assert report['mode']=='check' and not report['paid_generation_invoked']
        with pytest.raises(Exception):
            db.exec_driver_sql('DELETE FROM tenant')
    assert sha(path)==before


def test_legacy_snapshot_without_queue_is_supported(tmp_path):
    path,data,rows=snapshot(tmp_path,queue=False)
    with readonly_source(path) as db:
        metadata,report=source_plan(db,data)
        assert set(metadata.tables) == set(report['tables']) == rows.keys() | {'alembic_version'}
        assert not report['include_generation_tables']
        assert queue_metadata.tables.keys().isdisjoint(report['tables'])


@pytest.mark.parametrize('mutation',[
    "CREATE TABLE unknown_private_table (id TEXT PRIMARY KEY)",
    "ALTER TABLE tenant_member ADD COLUMN unknown_column TEXT",
    "DELETE FROM alembic_version",
    "UPDATE alembic_version SET version_num='old-revision'",
    "UPDATE user_account SET must_set_password=2",
    "UPDATE tenant SET name='secret' || char(0)",
    "UPDATE tenant SET id='orphan-parent'",
    "DELETE FROM generation_task",
    "UPDATE generation_task SET state='running'",
    "UPDATE generation_task SET state='prepared'",
    "UPDATE generation_task SET payload=json_set(payload,'$.execution_unconfirmed',1)",
    "UPDATE generation_task SET lease_token='old-lease'",
    "UPDATE generation_task SET root='unmatched-store'",
    "UPDATE generation_task SET family='unknown'",
    "UPDATE published_course SET lesson_json='{\"duplicate\":1,\"duplicate\":2}'",
    "UPDATE published_course SET lesson_json='{\"invalid\":NaN}'",
])
def test_preflight_rejects_incompatible_or_uncertain_source_without_writes(tmp_path,mutation):
    path,data,_=snapshot(tmp_path)
    engine=create_engine('sqlite:///'+path.as_posix())
    with engine.begin() as db:
        db.exec_driver_sql(mutation)
    engine.dispose()
    before=sha(path)
    with readonly_source(path) as db,pytest.raises(TransferError):
        source_plan(db,data)
    assert sha(path)==before


@pytest.mark.parametrize('relative',['materials/job_legacy.json','narration/narjob_fixture.json','video-jobs/vjob_old/job.json'])
def test_legacy_running_json_is_refused(tmp_path,relative):
    path,data,_=snapshot(tmp_path)
    target=data/relative
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps({'job_id':'legacy','status':'running'}),encoding='utf-8')
    with readonly_source(path) as db,pytest.raises(TransferError,match='JSON'):
        source_plan(db,data)


def test_imported_db_state_overrides_stale_legacy_json(tmp_path):
    path,data,_=snapshot(tmp_path)
    target=data/'materials/word-authoring/wa_fixture/job.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps({'job_id':'wa_fixture','status':'running'}),encoding='utf-8')
    with readonly_source(path) as db:
        source_plan(db,data)


def test_cli_requires_stop_assertion_and_never_prints_connection_secrets(tmp_path,monkeypatch,capsys):
    from tools.migrate_database import main
    path,data,_=snapshot(tmp_path)
    arguments=['--source',str(path),'--data-root',str(data)]
    assert main(arguments)==0
    capsys.readouterr()
    assert main([*arguments,'--apply'])==1
    assert '--confirm-stopped' in capsys.readouterr().out
    attempts = []

    def refused(**kwargs):
        attempts.append(kwargs['host'])
        raise RuntimeError('connection refused to secret-user:private-key@broken.invalid')

    monkeypatch.setattr('psycopg.connect', refused)
    monkeypatch.setenv('BAYES_MIGRATION_TARGET_URL','postgresql+psycopg://secret-user:private-key@broken.invalid/db')
    assert main([*arguments,'--apply','--confirm-stopped'])==1
    assert attempts == ['broken.invalid']
    output=capsys.readouterr().out
    assert 'private-key' not in output and 'secret-user' not in output and 'broken.invalid' not in output
