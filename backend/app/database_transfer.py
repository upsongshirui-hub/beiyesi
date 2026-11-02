"""Offline SQLite -> empty PostgreSQL transfer. Never imports the web app.

Files remain external. The caller must stop web/worker processes and supply a
consistent private snapshot; checking this database cannot prove they stopped.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import math
import sqlite3

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, MetaData, String, create_engine, inspect, select

from .generation_queue import metadata as queue_metadata, storage_identity

BACKEND = Path(__file__).resolve().parents[1]
QUEUE_NAMES = set(queue_metadata.tables)


class TransferError(ValueError):
    """Only operational context, never database values, URLs or credentials."""


def migration_config(connection=None):
    config = Config(str(BACKEND/'alembic.ini'))
    if connection is not None:
        config.attributes['connection'] = connection
    return config


def upgrade(connection):
    command.upgrade(migration_config(connection), 'head')


def expected_metadata(include_queue, include_documents=False):
    engine = create_engine('sqlite://')
    try:
        with engine.begin() as db:
            upgrade(db)
            if include_queue:
                queue_metadata.create_all(db)
            if include_documents:
                from .document_repository import metadata as document_metadata
                document_metadata.create_all(db)
            result = MetaData()
            result.reflect(db)
            return result
    finally:
        engine.dispose()


@contextmanager
def readonly_source(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise TransferError('源必须为现有 SQLite 快照文件')
    engine = create_engine('sqlite://', creator=lambda: sqlite3.connect(path.as_uri()+'?mode=ro', uri=True))
    try:
        with engine.connect() as db:
            db.exec_driver_sql('PRAGMA query_only=ON')
            db.exec_driver_sql('BEGIN')  # One stable snapshot, also with WAL sources.
            try:
                yield db
            finally:
                db.rollback()
    finally:
        engine.dispose()


def _schema(db):
    value = MetaData()
    value.reflect(db)
    return value


def _validate_schema(actual, expected):
    if set(actual.tables) != set(expected.tables):
        raise TransferError('数据库表集合与当前完整 Alembic/任务结构不一致；请先升级快照副本')
    for name, table in expected.tables.items():
        other = actual.tables[name]
        if set(other.c.keys()) != set(table.c.keys()):
            raise TransferError('数据库列集合不兼容：'+name)
        if list(other.primary_key.columns.keys()) != list(table.primary_key.columns.keys()):
            raise TransferError('数据库主键不兼容：'+name)
        for column in table.c:
            found = other.c[column.name]
            if found.type._type_affinity != column.type._type_affinity or found.nullable != column.nullable:
                raise TransferError('数据库列类型或可空性不兼容：'+name+'.'+column.name)


def _strict_json(raw):
    def invalid(_):
        raise TransferError('JSON 含不兼容的非有限数字')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise TransferError('JSON 存在重复键，拒绝丢弃或改写原值')
            result[key] = value
        return result
    return json.loads(raw, parse_constant=invalid, object_pairs_hook=unique)


def _normalize(value, column):
    if value is None:
        return None
    kind = column.type
    if isinstance(kind, JSON):
        return _strict_json(value) if isinstance(value, str) else value
    if isinstance(kind, DateTime):
        value = datetime.fromisoformat(value) if isinstance(value, str) else value
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    if isinstance(kind, Boolean):
        if value not in (0, 1):
            raise TransferError('布尔字段包含非 0/1 值')
        return bool(value)
    if isinstance(kind, Integer) and not isinstance(value, int):
        raise TransferError('整数字段包含非整数值')
    if isinstance(kind, Float) and not math.isfinite(value):
        raise TransferError('浮点字段包含非有限数字')
    if isinstance(kind, String):
        if not isinstance(value, str) or '\x00' in value or kind.length and len(value) > kind.length:
            raise TransferError('文本字段类型、长度或空字符不兼容')
    return value


def _rows(db, table, *, source, reset_heartbeat=True):
    names = sorted(table.c.keys())
    primary = list(table.primary_key.columns.keys())
    if source:
        # SQLite raw values retain SQL NULL vs the JSON literal null.
        quote = db.dialect.identifier_preparer.quote
        statement = 'SELECT '+','.join(quote(name) for name in names)+' FROM '+quote(table.name)
        statement += ' ORDER BY '+','.join(quote(name) for name in primary)
        result = db.exec_driver_sql(statement).mappings()
    else:
        columns = [table.c[name] for name in names]
        columns.extend(column.is_(None).label('__null_'+column.name) for column in table.c if isinstance(column.type, JSON))
        result = db.execute(select(*columns).order_by(*[table.c[name] for name in primary])).mappings()
    for raw in result:
        row, canonical = {}, {}
        for name in names:
            column = table.c[name]
            value = raw[name]
            if source and table.name == 'generation_worker' and name == 'seen' and reset_heartbeat:
                value = 0.0  # A copied heartbeat must not imply a live target worker.
            if isinstance(column.type, JSON):
                sql_null = value is None if source else raw['__null_'+name]
                decoded = _normalize(value, column) if source else value
                row[name] = None if sql_null else JSON.NULL if decoded is None else decoded
                canonical[name] = {'sql_null': bool(sql_null), 'value': decoded}
            else:
                normalized = _normalize(value, column)
                row[name] = normalized
                canonical[name] = normalized.isoformat(timespec='microseconds') if isinstance(normalized, datetime) else normalized
        encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode()
        yield row, encoded


def _signature(db, table, *, source):
    # Database collations may order UUID/text keys differently. Compare the
    # complete multiset of row digests, including multiplicity, in byte order.
    rows = []
    for _, encoded in _rows(db, table, source=source):
        rows.append(hashlib.sha256(encoded).digest())
    digest = hashlib.sha256()
    for value in sorted(rows):
        digest.update(value)
    return {'rows': len(rows), 'sha256': digest.hexdigest()}


def _quiescent(db, metadata, data_root):
    known = set()
    identities = {'word': storage_identity(data_root/'materials/word-authoring'),
                  'video': storage_identity(data_root/'video-jobs')}
    if 'generation_task' in metadata.tables:
        for row in db.execute(select(metadata.tables['generation_task'])).mappings():
            known.add(row['job_id'])
            payload = row['payload']
            if row['state'] != 'done' or payload.get('execution_unconfirmed') or payload.get('status') in {'queued','running','retrying','finalizing'}:
                raise TransferError('存在活跃或执行未确认的任务，请停机核对后再迁移')
            if row['lease_token'] is not None or row['lease_until'] is not None or row['active_key'] is not None:
                raise TransferError('任务残留有效执行占用，请核对源任务状态')
            if row['family'] not in identities or row['root'] != identities[row['family']]:
                raise TransferError('任务目录标识与待迁移成果目录不匹配')
        events = metadata.tables['generation_event']
        task = metadata.tables['generation_task']
        if db.execute(select(events.c.job_id).outerjoin(task, events.c.job_id == task.c.job_id)
                      .where(task.c.job_id.is_(None)).limit(1)).first():
            raise TransferError('任务事件缺少对应任务')
    for pattern in ['materials/job_*.json','materials/word-authoring/wa_*/job.json','video-jobs/*/job.json',
                    'narration/narjob_*.json']:
        for path in data_root.glob(pattern):
            try:
                job = json.loads(path.read_text(encoding='utf-8'))
                if job.get('job_id') in known:
                    continue  # The imported database state is authoritative.
                if job.get('status') in {'queued','running','retrying','finalizing'}:
                    raise TransferError('历史 JSON 仍有活跃任务，请停止并核对后再迁移')
            except (OSError, ValueError, TypeError, AttributeError) as error:
                if isinstance(error, TransferError):
                    raise
                raise TransferError('任务 JSON 无法完整检查') from None


def source_plan(db, data_root):
    data_root = Path(data_root).resolve(strict=True)
    if not data_root.is_dir():
        raise TransferError('成果快照必须是完整 backend/data 目录')
    sqlite_source = db.dialect.name == 'sqlite'
    if sqlite_source and (db.exec_driver_sql('PRAGMA integrity_check').scalar() != 'ok' or db.exec_driver_sql('PRAGMA foreign_key_check').first()):
        raise TransferError('SQLite 完整性或外键检查未通过')
    if db.dialect.name not in {'sqlite', 'postgresql'}:
        raise TransferError('仅支持 SQLite 或 PostgreSQL')
    actual = _schema(db)
    if inspect(db).get_view_names():
        raise TransferError('源含未支持的视图，请人工检查')
    include_queue = bool(set(actual.tables) & QUEUE_NAMES)
    if include_queue and not QUEUE_NAMES.issubset(actual.tables):
        raise TransferError('源任务表不完整')
    from .document_repository import metadata as document_metadata, identity as document_identity
    document_names = set(document_metadata.tables)
    include_documents = bool(set(actual.tables) & document_names)
    if include_documents and not document_names.issubset(actual.tables):
        raise TransferError('源文档表不完整')
    expected = expected_metadata(include_queue, include_documents)
    _validate_schema(actual, expected)
    heads = set(db.execute(select(actual.tables['alembic_version'])).scalars())
    if heads != set(ScriptDirectory.from_config(migration_config()).get_heads()):
        raise TransferError('源 Alembic 版本不是当前版本，请先升级快照副本')
    _quiescent(db, actual, data_root)
    if include_documents:
        identities = {document_identity(data_root/k):k for k in ('materials', 'narration')}
        for row in db.execute(select(actual.tables['document_store'])).mappings():
            if identities.get(row['store_id']) != row['kind']:
                raise TransferError('文档目录标识与数据库不匹配')
        for row in db.execute(select(actual.tables['document_record'])).mappings():
            if not row['deleted'] and row['family'] == 'narration' and row['payload'].get('status') == 'generating':
                raise TransferError('数据库仍有制作中的讲解，请停止并核对后再迁移')
    from .narration_auto_repository import storage_mode
    narration_auto_storage = storage_mode(db)
    signatures = {name: _signature(db, table, source=sqlite_source) for name, table in actual.tables.items()}
    return actual, {'mode':'check','tables':signatures,'include_generation_tables':include_queue,
                    'include_document_tables':include_documents,
                    'narration_auto_storage':narration_auto_storage,
                    'source_read_only':True,'worker_heartbeats_reset_on_copy':include_queue,
                    'files_transferred':False,'paid_generation_invoked':False}


def transfer(db, target_engine, data_root):
    if db.dialect.name != 'sqlite':
        raise TransferError('迁移源必须为 SQLite；PostgreSQL 备份请使用 site_backup.py')
    if target_engine.dialect.name != 'postgresql':
        raise TransferError('目标必须为独立的空 PostgreSQL 数据库')
    source, report = source_plan(db, data_root)
    try:
        with target_engine.begin() as target:
            # One cooperative migration at a time; emptiness is checked under the lock.
            target.exec_driver_sql('SELECT pg_advisory_xact_lock(7328104201101)')
            inspector = inspect(target)
            schemas = [name for name in inspector.get_schema_names()
                       if name != 'information_schema' and not name.startswith('pg_')]
            if any(inspector.get_table_names(schema=schema) or inspector.get_view_names(schema=schema)
                   or inspector.get_materialized_view_names(schema=schema) for schema in schemas):
                raise TransferError('目标不是空数据库；拒绝覆盖或合并已有数据')
            upgrade(target)
            if report['include_generation_tables']:
                queue_metadata.create_all(target)
            if report['include_document_tables']:
                from .document_repository import metadata as document_metadata
                document_metadata.create_all(target)
            destination = _schema(target)
            _validate_schema(destination, expected_metadata(report['include_generation_tables'], report['include_document_tables']))
            # Alembic initialized its marker. Replace just that known new row.
            target.execute(destination.tables['alembic_version'].delete())
            for table in destination.tables.values():
                for column in table.c:
                    if isinstance(column.type, JSON):
                        column.type.none_as_null = True
            for table in destination.sorted_tables:
                batch = []
                for row, _ in _rows(db, source.tables[table.name], source=True):
                    batch.append(row)
                    if len(batch) == 200:
                        target.execute(table.insert(), batch)
                        batch.clear()
                if batch:
                    target.execute(table.insert(), batch)
                actual = _signature(target, table, source=False)
                if actual != report['tables'][table.name]:
                    raise TransferError('迁移后的数据核对失败：'+table.name)
            report.update(mode='applied', all_table_signatures_match=True, transaction_committed=True)
    except TransferError:
        raise
    except Exception:
        # SQLAlchemy/psycopg exceptions can contain passwords or complete lesson JSON.
        raise TransferError('迁移未确认成功；未提交事务会回滚。请只读核对目标状态与连接权限，勿覆盖或合并重试') from None
    return report
