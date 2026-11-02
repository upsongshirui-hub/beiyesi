"""Stopped, strict import of only the legacy narration preference/event files."""
import hashlib
import json
from pathlib import Path
import stat

from sqlalchemy import select

from .database_transfer import TransferError, _quiescent, _schema, _strict_json
from .document_repository import DocumentRepository, encode, identity, records, stores
from .narration_auto_repository import (EVENT_FAMILY, FAMILIES, PREF_FAMILY, STATE_FAMILY, STATE_ID,
    event_id, preference_id, storage_mode, validate_event, validate_preference)

PREFS_FILE = 'narration_prefs.json'
LEDGER_FILE = 'narration_auto_redo.json'


def _regular(path, *, directory=False):
    value = path.lstat()
    if (stat.S_ISLNK(value.st_mode) or getattr(value, 'st_file_attributes', 0) & 0x400
            or not (stat.S_ISDIR(value.st_mode) if directory else stat.S_ISREG(value.st_mode))):
        raise TransferError('讲解迁移目录或文件含链接、重解析点或不支持的类型')


def inspect_files(data_root):
    root = Path(data_root).absolute()
    try:
        _regular(root, directory=True)
        _regular(root/'materials', directory=True)
        _regular(root/'narration', directory=True)
    except OSError:
        raise TransferError('需要已有且完整的材料与讲解数据目录') from None
    values, hashes = {}, {}
    for kind in ('materials', 'narration'):
        marker = root/kind/'.document-store-id'
        try:
            _regular(marker)
            hashes[kind+'/.document-store-id'] = hashlib.sha256(marker.read_bytes()).hexdigest()
        except OSError:
            raise TransferError('缺少文档目录标识；请先完成文档数据库导入') from None
    for name, default in ((PREFS_FILE, {}), (LEDGER_FILE, [])):
        path = root/'narration'/name
        try:
            if path.exists() or path.is_symlink():
                _regular(path)
                raw = path.read_bytes()
                values[name] = _strict_json(raw.decode('utf-8'))
                hashes[name] = hashlib.sha256(raw).hexdigest()
            else:
                values[name], hashes[name] = default, None
        except TransferError:
            raise
        except (OSError, ValueError, UnicodeError):
            raise TransferError('讲解偏好或账本文件无法完整检查；未导入记录') from None
    if not isinstance(values[PREFS_FILE], dict) or not isinstance(values[LEDGER_FILE], list):
        raise TransferError('讲解偏好须为对象，自动重做账本须为数组')
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return root, values[PREFS_FILE], values[LEDGER_FILE], hashes, digest


def _preflight(db, root, preferences, events):
    actual = _schema(db)
    if not {'tenant_member', 'document_store', 'document_record'}.issubset(actual.tables):
        raise TransferError('请先将匹配站点的教材与讲解显式导入文档数据库')
    ids = {kind: identity(root/kind) for kind in ('materials', 'narration')}
    if any(value is None for value in ids.values()):
        raise TransferError('缺少文档目录标识；请先完成文档数据库导入')
    registered = {(row['store_id'], row['kind']) for row in db.execute(select(stores)).mappings()}
    if registered != {(value, kind) for kind, value in ids.items()}:
        raise TransferError('数据库和材料/讲解目录不匹配；禁止合并旧副本')
    _quiescent(db, actual, root)
    if db.execute(select(records.c.record_id).where(records.c.family.in_(FAMILIES)).limit(1)).first():
        raise TransferError('讲解偏好或账本已入库或状态不完整；禁止从旧 JSON 重复覆盖')
    sources = {}
    for row in db.execute(select(records).where(records.c.family.in_(('source', 'narration')))).mappings():
        if row['family'] == 'source' and row['store_id'] == ids['materials']:
            sources[row['record_id']] = row['payload']
        elif row['family'] == 'narration' and not row['deleted'] and row['payload'].get('status') == 'generating':
            raise TransferError('仍有制作中的讲解，请停止并核对后导入')
    member_table = actual.tables['tenant_member']
    members = {row['id']: row['tenant_id'] for row in db.execute(
        select(member_table.c.id, member_table.c.tenant_id)).mappings()}
    payloads = []
    for owner_id, entry in preferences.items():
        if owner_id not in members or not isinstance(entry, dict):
            raise TransferError('讲解偏好所属账号不存在，或偏好结构不合法')
        value = {'tenant_id': members[owner_id], 'owner_id': owner_id,
                 'auto_redo': entry.get('auto_redo', True), 'updated_at': entry.get('updated_at')}
        validate_preference(value)
        payloads.append((PREF_FAMILY, preference_id(value['tenant_id'], owner_id), value))
    for sequence, value in enumerate(events, start=1):
        validate_event(value)
        if members.get(value['owner_id']) != value['tenant_id']:
            raise TransferError('自动重做账本所属账号或租户与数据库不符')
        source = sources.get(value['source_document_id'])
        if not isinstance(source, dict) or (source.get('tenant_id'), source.get('owner_id')) != (
                value['tenant_id'], value['owner_id']):
            raise TransferError('自动重做账本缺少对应教材，或教材归属不符')
        payloads.append((EVENT_FAMILY, event_id(sequence), {'sequence': sequence, 'event': value}))
    return ids['narration'], payloads


def check(engine, data_root):
    root, prefs, events, _, digest = inspect_files(data_root)
    with engine.connect() as db:
        if engine.dialect.name == 'sqlite':
            db.exec_driver_sql('BEGIN')
        elif engine.dialect.name == 'postgresql':
            db.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        else:
            raise TransferError('仅支持 SQLite 或 PostgreSQL')
        _preflight(db, root, prefs, events)
    return {'mode': 'check', 'preferences': len(prefs), 'events': len(events),
            'manifest_sha256': digest, 'source_files_preserved': True, 'paid_generation_invoked': False}


def apply(engine, data_root):
    root, prefs, events, hashes, digest = inspect_files(data_root)
    if engine.dialect.name not in {'sqlite', 'postgresql'}:
        raise TransferError('仅支持 SQLite 或 PostgreSQL')
    try:
        with DocumentRepository(engine).transaction() as db:
            if engine.dialect.name == 'postgresql':
                db.exec_driver_sql('SELECT pg_advisory_xact_lock(7328104201104)')
            store_id, payloads = _preflight(db, root, prefs, events)
            payloads.append((STATE_FAMILY, STATE_ID, {'format_version': 1, 'manifest_sha256': digest,
                'initial_preference_count': len(prefs), 'initial_event_count': len(events)}))
            expected = {}
            for family, record_id, payload in payloads:
                value = encode(payload)
                db.execute(records.insert().values(store_id=store_id, family=family, record_id=record_id,
                    version=1, deleted=False, payload=value))
                expected[(family, record_id)] = value
            actual = {(row['family'], row['record_id']): row['payload'] for row in db.execute(
                select(records).where(records.c.store_id == store_id, records.c.family.in_(FAMILIES))).mappings()}
            if actual != expected or inspect_files(root)[3] != hashes or storage_mode(db) != 'database':
                raise TransferError('讲解偏好或账本导入复核失败、源文件已变化；事务已中止')
    except TransferError:
        raise
    except Exception:
        raise TransferError('讲解偏好与账本导入未确认成功；请只读核对数据库，原 JSON 已保留') from None
    return {'mode': 'applied', 'preferences': len(prefs), 'events': len(events),
            'manifest_sha256': digest, 'all_records_match': True, 'source_files_preserved': True,
            'paid_generation_invoked': False}
