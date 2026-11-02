"""Transactional long-job state. Expired work is interrupted, never replayed.

The optional worker mode uses the application's database. Artifacts stay in the
shared workspace. JSON files are imported without changing their originals.
"""
from collections.abc import MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import os
import time
from uuid import uuid4

from sqlalchemy import Column, Float, Integer, JSON, MetaData, String, Table, or_, select
from sqlalchemy.exc import IntegrityError

from .core import AppError

metadata = MetaData()
tasks = Table('generation_task', metadata,
    Column('job_id', String(100), primary_key=True),
    Column('family', String(16), nullable=False),
    Column('root', String(1200), nullable=False),
    Column('payload', JSON, nullable=False),
    Column('version', Integer, nullable=False),
    Column('state', String(20), nullable=False, index=True),
    Column('active_key', String(64), unique=True),
    Column('control', String(16)),
    Column('lease_token', String(64)),
    Column('lease_until', Float),
    Column('created', Float, nullable=False),
    Column('event_seq', Integer, nullable=False, default=0))
events = Table('generation_event', metadata,
    Column('job_id', String(100), primary_key=True),
    Column('seq', Integer, primary_key=True),
    Column('payload', JSON, nullable=False))
workers = Table('generation_worker', metadata,
    Column('worker_id', String(200), primary_key=True),
    Column('seen', Float, nullable=False))

ACTIVE = {'queued', 'running', 'retrying'}
lease_context = ContextVar('generation_lease', default=None)


class LeaseLost(RuntimeError):
    pass


def root_identity(root):
    return str(Path(root).resolve())


def storage_identity(root, *, create=False):
    """A copied/moved workspace keeps its identity; a wrong volume does not."""
    root = Path(root).resolve()
    marker = root/'.generation-store-id'
    if create and not marker.exists():
        root.mkdir(parents=True, exist_ok=True)
        temporary = root/('.generation-store-id-'+uuid4().hex+'.tmp')
        try:
            with temporary.open('x', encoding='ascii') as handle:
                handle.write(uuid4().hex+'\n')
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(temporary, marker)  # Exclusive atomic publication of a complete identity.
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)
    if not marker.exists():
        return 'uninitialized:'+str(root)
    if marker.is_symlink():
        raise ValueError('Storage marker cannot be a symlink')
    identity = marker.read_text(encoding='ascii').strip()
    if len(identity) != 32 or any(c not in '0123456789abcdef' for c in identity):
        raise ValueError('Invalid generation storage identity')
    return 'store:'+identity


def _payload(row):
    job = deepcopy(row['payload'])
    job['_task_version'] = row['version']
    job['event_seq'] = row['event_seq']
    if row['control']:
        job[row['control'] + '_requested'] = True
    return job


def _stopped(job, family, control=None, *, unconfirmed=False):
    if control:
        job['status'] = 'paused' if control == 'pause' else 'cancelled'
        job[control + '_requested'] = True
        job['detail'] = '任务已暂停，成果与检查点已保留' if control == 'pause' else '任务已取消，成果与检查点已保留'
    elif family == 'word':
        job.update(status='interrupted', error_message='执行器已中断，成果与检查点已保留；可手动继续。',
                   detail='执行状态未确认，不会自动重新调用模型')
    else:
        job.update(status='failed', error_code='WORKER_RESTARTED', error_kind='needs_manual',
                   error='执行器已中断，已保留成果；请核对后手动重试，平台不会自动重放付费提交。')
    job['updated_at'] = datetime.now(timezone.utc).isoformat()
    job['execution_unconfirmed'] = unconfirmed
    return job


class JobRepository:
    def __init__(self, engine, *, clock=time.time, initialize=True):
        self.engine, self.clock = engine, clock
        if initialize:
            metadata.create_all(engine)

    @contextmanager
    def transaction(self):
        with self.engine.connect() as connection:
            if self.engine.dialect.name == 'sqlite':
                connection.exec_driver_sql('BEGIN IMMEDIATE')
            else:
                connection.begin()
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def _row(self, db, job_id):
        return db.execute(select(tasks).where(tasks.c.job_id == job_id).with_for_update()).mappings().first()

    def get(self, job_id, root=None):
        with self.engine.connect() as db:
            row = db.execute(select(tasks).where(tasks.c.job_id == job_id)).mappings().first()
        if row is None or root is not None and row['root'] != storage_identity(root):
            return None
        return _payload(row)

    def listing(self, family, root):
        with self.engine.connect() as db:
            rows = db.execute(select(tasks).where(tasks.c.family == family, tasks.c.root == storage_identity(root))).mappings().all()
        return {r['job_id']: _payload(r) for r in rows}

    def _allowed(self, row, job):
        token = lease_context.get()
        if row['state'] == 'running':
            if token is None:
                raise AppError(409, 'GENERATION_JOB_ACTIVE', '执行器正在完成任务，请稍后刷新再操作')
            if token != (row['job_id'], row['lease_token']) or row['lease_until'] <= self.clock():
                raise LeaseLost('任务执行权已失效，拒绝覆盖状态')
        elif token is not None:
            raise LeaseLost('任务已停止，拒绝旧执行器写入')
        if row['version'] != job.get('_task_version'):
            raise AppError(409, 'GENERATION_STATE_CONFLICT', '任务状态已变化，请刷新后重试')

    def save(self, family, root, job, *, importing=False):
        root_path = Path(root).resolve()
        root = storage_identity(root_path, create=True)
        value = deepcopy({k: v for k, v in job.items() if k != '_task_version'})
        job_id = value['job_id']
        active_key = None
        if family == 'word' and value.get('status') in ACTIVE:
            active_key = hashlib.sha256(repr((root, value.get('tenant_id'), value.get('owner_id'), value.get('source_document_id'))).encode()).hexdigest()
        try:
            with self.transaction() as db:
                row = self._row(db, job_id)
                if row:
                    if row['root'] != root or row['family'] != family:
                        raise AppError(409, 'GENERATION_STORAGE_MISMATCH', '任务存储目录与当前服务配置不一致')
                    if importing:
                        return
                    self._allowed(row, job)
                    if row['state'] == 'done' and row['payload'].get('execution_unconfirmed') and value.get('status') in ACTIVE:
                        raise AppError(409, 'GENERATION_EXECUTION_UNCONFIRMED', '请维护者确认旧执行器及子进程已停止后，再解锁重试；成果已保留')
                    restarting = row['state'] == 'done' and value.get('status') in ACTIVE
                    if restarting:
                        value.update(cancel_requested=False, pause_requested=False, shutdown_requested=False)
                    # A new explicit attempt starts with fresh controls; while
                    # running, controls survive every stale payload save.
                    if row['control'] and not restarting:
                        value[row['control'] + '_requested'] = True
                        if value.get('status') not in ACTIVE:
                            _stopped(value, family, row['control'])
                    state = row['state']
                    if state == 'done' and value.get('status') in ACTIVE:
                        state = 'prepared'
                    version = row['version'] + 1
                    db.execute(tasks.update().where(tasks.c.job_id == job_id).values(
                        payload=value, version=version, state=state,
                        active_key=row['active_key'] if row['state'] == 'running' else active_key,
                        control=row['control'] if row['state'] == 'running' else None,
                        created=self.clock() if state == 'prepared' else row['created']))
                else:
                    if importing and value.get('status') in ACTIVE:
                        _stopped(value, family, unconfirmed=True)
                        active_key = None
                    version = 1
                    state = 'done' if importing or value.get('status') not in ACTIVE else 'prepared'
                    db.execute(tasks.insert().values(job_id=job_id, family=family, root=root,
                        payload=value, version=version, state=state, active_key=active_key,
                        created=self.clock(), event_seq=int(value.get('event_seq') or 0)))
            job.update(value, _task_version=version)
        except IntegrityError as exc:
            if importing and self.get(job_id, root_path):
                return
            raise AppError(409, 'GENERATION_JOB_ACTIVE', '已有相同教材或视频的制作任务，请刷新查看') from exc

    def enqueue(self, job_id):
        with self.transaction() as db:
            row = self._row(db, job_id)
            if not row or row['state'] != 'prepared' or row['payload'].get('status') not in ACTIVE:
                raise AppError(409, 'GENERATION_NOT_PREPARED', '任务输入尚未准备完成或已经提交')
            db.execute(tasks.update().where(tasks.c.job_id == job_id).values(state='queued'))

    def claim(self, worker_id, roots, lease_seconds=60):
        now = self.clock()
        locations = {storage_identity(p): root_identity(p) for p in roots}
        with self.transaction() as db:
            row = db.execute(select(tasks).where(tasks.c.state == 'queued',
                tasks.c.root.in_(locations)).order_by(tasks.c.created, tasks.c.job_id)
                .with_for_update(skip_locked=True).limit(1)).mappings().first()
            if not row:
                return None
            token = uuid4().hex
            db.execute(tasks.update().where(tasks.c.job_id == row['job_id']).values(
                state='running', lease_token=token, lease_until=now+lease_seconds))
            return {'job_id': row['job_id'], 'family': row['family'], 'root': locations[row['root']],
                    'token': token, 'worker_id': worker_id, 'job': _payload(row)}

    def renew(self, claim, lease_seconds=60):
        now = self.clock()
        with self.transaction() as db:
            changed = db.execute(tasks.update().where(tasks.c.job_id == claim['job_id'],
                tasks.c.state == 'running', tasks.c.lease_token == claim['token'], tasks.c.lease_until > now)
                .values(lease_until=now+lease_seconds)).rowcount
        if changed != 1:
            raise LeaseLost('执行器租约已失效')

    def control(self, job_id, action):
        if action not in {'pause', 'cancel'}:
            raise ValueError('Unsupported control')
        with self.transaction() as db:
            row = self._row(db, job_id)
            if not row:
                raise KeyError(job_id)
            if action == 'pause' and row['family'] != 'word':
                raise ValueError('Video jobs support cancel only')
            if row['payload'].get('status') not in ACTIVE:
                return _payload(row)
            action = 'cancel' if row['control'] == 'cancel' else action
            if row['state'] == 'running':
                db.execute(tasks.update().where(tasks.c.job_id == job_id).values(control=action))
            else:
                value = _stopped(deepcopy(row['payload']), row['family'], action)
                db.execute(tasks.update().where(tasks.c.job_id == job_id).values(
                    state='done', active_key=None, control=action, payload=value, version=row['version']+1))
        return self.get(job_id)

    def finish(self, claim, *, interrupted=False, unconfirmed=False):
        with self.transaction() as db:
            row = self._row(db, claim['job_id'])
            if not row or row['state'] != 'running' or row['lease_token'] != claim['token'] or row['lease_until'] <= self.clock():
                raise LeaseLost('拒绝过期执行器结束任务')
            value = deepcopy(row['payload'])
            if interrupted or value.get('status') in ACTIVE:
                _stopped(value, row['family'], row['control'], unconfirmed=unconfirmed)
            db.execute(tasks.update().where(tasks.c.job_id == claim['job_id']).values(
                state='done', payload=value, version=row['version']+1,
                lease_token=None, lease_until=None, active_key=None))

    def reap_expired(self):
        with self.transaction() as db:
            rows = db.execute(select(tasks).where(or_(
                (tasks.c.state == 'running') & (tasks.c.lease_until <= self.clock()),
                (tasks.c.state == 'prepared') & (tasks.c.created <= self.clock()-300)))
                              .with_for_update()).mappings().all()
            for row in rows:
                value = _stopped(deepcopy(row['payload']), row['family'], row['control'],
                                 unconfirmed=row['state'] == 'running')
                db.execute(tasks.update().where(tasks.c.job_id == row['job_id']).values(
                    state='done', payload=value, version=row['version']+1,
                    lease_token=None, lease_until=None, active_key=None))
        return len(rows)

    def acknowledge_stopped(self, job_id):
        """Operator assertion only: no process termination and no paid dispatch."""
        with self.transaction() as db:
            row = self._row(db, job_id)
            if not row or row['state'] != 'done' or not row['payload'].get('execution_unconfirmed'):
                raise AppError(409, 'GENERATION_ACK_NOT_ALLOWED', '任务未处于等待确认停止的状态')
            value = deepcopy(row['payload'])
            value.update(execution_unconfirmed=False, execution_stopped_acknowledged_at=datetime.now(timezone.utc).isoformat())
            db.execute(tasks.update().where(tasks.c.job_id == job_id).values(payload=value, version=row['version']+1))

    def add_event(self, job, event):
        with self.transaction() as db:
            row = self._row(db, job['job_id'])
            self._allowed(row, job)
            seq = row['event_seq']+1
            event = {**event, 'seq': seq}
            db.execute(events.insert().values(job_id=job['job_id'], seq=seq, payload=event))
            db.execute(tasks.update().where(tasks.c.job_id == job['job_id']).values(event_seq=seq))
        job['event_seq'] = seq
        return event

    def read_events(self, job_id, after=0, limit=200):
        with self.engine.connect() as db:
            return list(db.execute(select(events.c.payload).where(events.c.job_id == job_id, events.c.seq > after)
                                   .order_by(events.c.seq).limit(limit)).scalars())

    def heartbeat(self, worker_id):
        with self.transaction() as db:
            row = db.execute(select(workers).where(workers.c.worker_id == worker_id).with_for_update()).first()
            if row:
                db.execute(workers.update().where(workers.c.worker_id == worker_id).values(seen=self.clock()))
            else:
                db.execute(workers.insert().values(worker_id=worker_id, seen=self.clock()))

    def healthy(self, worker_id, max_age=30):
        with self.engine.connect() as db:
            seen = db.execute(select(workers.c.seen).where(workers.c.worker_id == worker_id)).scalar()
        return seen is not None and self.clock()-seen < max_age


class DatabaseJobs(MutableMapping):
    """Compatibility facade with fresh reads; it never keeps a process index."""
    def __init__(self, repository, family, root):
        self.repository, self.family, self.root = repository, family, root

    def __getitem__(self, key):
        job = self.repository.get(key, self.root)
        if job is None:
            raise KeyError(key)
        return job

    def __setitem__(self, key, job):
        if key != job['job_id']:
            raise ValueError('Job identity mismatch')
        self.repository.save(self.family, self.root, job)

    def __delitem__(self, key):
        raise TypeError('Historical tasks are retained')

    def __iter__(self):
        return iter(self.repository.listing(self.family, self.root))

    def __len__(self):
        return len(self.repository.listing(self.family, self.root))

    def values(self):
        return self.repository.listing(self.family, self.root).values()


def enabled(settings):
    return settings.generation_execution == 'worker'
