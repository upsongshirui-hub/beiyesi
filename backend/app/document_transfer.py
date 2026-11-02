"""Strict, explicit import of JSON document metadata into the matching database.

No application startup, provider calls or file deletion. The operator stops all
writers first. A read-only check never creates tables, markers or directories.
"""
import hashlib
import json
from pathlib import Path

from sqlalchemy import inspect, select

from .database_transfer import TransferError, _quiescent, _schema, _strict_json
from .document_repository import DocumentRepository, encode, identity, metadata, records, stores


def _id(value, prefix):
    if not isinstance(value, str) or not value.startswith(prefix) or len(value) > 120 or any(
        c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in value
    ):
        raise TransferError('文档标识不合法')
    return value


def inspect_files(data_root):
    """Validate every recognized record, including soft-deleted sources/orphans."""
    from .qmd import DirectoryConfirmation, QmdDocument, SourceDocument
    root = Path(data_root).resolve(strict=True)
    if not root.is_dir():
        raise TransferError('需要完整的数据目录快照')
    if not (root/'materials').is_dir() or (root/'materials').is_symlink() or (root/'narration').is_symlink():
        raise TransferError('数据目录缺少 materials，或材料/讲解目录是符号链接')
    result, hashes, sources, revisions = [], {}, {}, {}
    patterns = [('materials', 'source', 'src_*.json'), ('materials', 'revision', 'rev_*.json'),
                ('narration', 'narration', 'nar_*.json')]
    for kind, family, pattern in patterns:
        for path in sorted((root/kind).glob(pattern)):
            try:
                if path.is_symlink():
                    raise ValueError('symlink')
                raw = path.read_bytes()
                value = _strict_json(raw.decode('utf-8'))
                if not isinstance(value, dict):
                    raise ValueError('not object')
                if family == 'source':
                    source = SourceDocument.model_validate(value['source'])
                    record_id = _id(source.source_document_id, 'src_')
                    if value.get('confirmation'):
                        DirectoryConfirmation.model_validate(value['confirmation'])
                    for key in ('qmd', 'confirmed_qmd'):
                        if value.get(key):
                            QmdDocument.model_validate(value[key])
                    history = value.get('revision_ids', [])
                    if not isinstance(history, list) or len(history) != len(set(history)):
                        raise ValueError('bad history')
                    for revision_id in history:
                        _id(revision_id, 'rev_')
                    if value.get('head_revision_id') != (history[-1] if history else None):
                        raise ValueError('head missing from history')
                    original = root/'materials'/f'{record_id}.source'
                    if original.is_symlink() or not original.is_file():
                        raise ValueError('missing original')
                    digest = hashlib.sha256(original.read_bytes()).hexdigest()
                    if digest != source.source_sha256:
                        raise ValueError('source digest mismatch')
                    hashes[original.relative_to(root).as_posix()] = digest
                    sources[record_id] = value
                elif family == 'revision':
                    record_id = _id(value['revision_id'], 'rev_')
                    _id(value['source_document_id'], 'src_')
                    if value.get('parent_revision_id'):
                        _id(value['parent_revision_id'], 'rev_')
                    for key in ('qmd', 'confirmed_qmd'):
                        if value.get(key):
                            QmdDocument.model_validate(value[key])
                    if value.get('confirmation'):
                        DirectoryConfirmation.model_validate(value['confirmation'])
                    revisions[record_id] = value
                else:
                    record_id = _id(value['id'], 'nar_')
                    _id(value['source_document_id'], 'src_')
                    if not isinstance(value.get('scenes'), list) or not isinstance(value.get('section_block_id'), str):
                        raise ValueError('invalid narration')
                if path.stem != record_id:
                    raise ValueError('filename identity mismatch')
                if family != 'revision' and not (value.get('tenant_id') and value.get('owner_id')):
                    raise ValueError('missing ownership')
                result.append((kind, family, record_id, value))
                hashes[path.relative_to(root).as_posix()] = hashlib.sha256(raw).hexdigest()
            except Exception:
                raise TransferError('文档验证失败：'+path.relative_to(root).as_posix()+'；未导入任何记录') from None
    for source_id, value in sources.items():
        previous = None
        for revision_id in value.get('revision_ids', []):
            row = revisions.get(revision_id)
            if not row or row['source_document_id'] != source_id or row.get('parent_revision_id') != previous:
                raise TransferError('历史版本缺失、归属不符或父版本链不完整')
            previous = revision_id
    for row in revisions.values():
        if row['source_document_id'] not in sources:
            raise TransferError('历史版本缺少对应教材')
    for kind, family, _, row in result:
        if family == 'narration':
            source = sources.get(row['source_document_id'])
            if not source or (row['tenant_id'], row['owner_id']) != (source['tenant_id'], source['owner_id']):
                raise TransferError('讲解缺少对应教材或归属不一致')
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return root, result, hashes, digest


def _preflight(db, root, rows):
    actual = _schema(db)
    if 'tenant_member' not in actual.tables:
        raise TransferError('请先准备并升级匹配的业务数据库')
    _quiescent(db, actual, root)
    members = actual.tables['tenant_member']
    ownership = set(db.execute(select(members.c.tenant_id, members.c.id)).tuples())
    for _, family, _, row in rows:
        if family == 'narration' and row.get('status') == 'generating':
            raise TransferError('仍有制作中的讲解，请停止并核对后再导入')
        if family != 'revision' and (row['tenant_id'], row['owner_id']) not in ownership:
            raise TransferError('文档所属账号不在目标数据库中；请选择匹配的数据库和数据目录')
    existing = set(actual.tables) & set(metadata.tables)
    if existing and existing != set(metadata.tables):
        raise TransferError('文档数据库结构不完整')
    for kind in ('materials', 'narration'):
        store_id = identity(root/kind)
        if existing and store_id and db.execute(select(stores.c.store_id).where(stores.c.store_id == store_id)).first():
            raise TransferError('该目录已入库；禁止从旧 JSON 覆盖数据库，请使用数据库备份恢复')
    # Refuse pairing preserved JSON with a different registered directory ID.
    if existing and db.execute(select(stores.c.store_id).limit(1)).first():
        raise TransferError('数据库已有文档仓库；禁止合并或重新导入旧副本')


def check(engine, data_root):
    root, rows, _, digest = inspect_files(data_root)
    with engine.connect() as db:
        if engine.dialect.name == 'sqlite':
            db.exec_driver_sql('BEGIN')
        _preflight(db, root, rows)
    return {'mode':'check', 'records':{family:sum(row[1] == family for row in rows)
            for family in ('source', 'revision', 'narration')}, 'manifest_sha256':digest,
            'source_files_preserved':True, 'paid_generation_invoked':False}


def apply(engine, data_root):
    root, rows, hashes, digest = inspect_files(data_root)
    with engine.connect() as db:
        _preflight(db, root, rows)
    ids = {kind:identity(root/kind, create=True) for kind in ('materials', 'narration')}
    repository = DocumentRepository(engine)
    try:
        with repository.transaction() as db:
            if engine.dialect.name == 'postgresql':
                db.exec_driver_sql('SELECT pg_advisory_xact_lock(7328104201102)')
            _preflight(db, root, rows)
            metadata.create_all(db)
            for kind, store_id in ids.items():
                db.execute(stores.insert().values(store_id=store_id, kind=kind, manifest_sha256=digest))
            for kind, family, record_id, value in rows:
                payload = encode(value)
                db.execute(records.insert().values(store_id=ids[kind], family=family, record_id=record_id,
                                                  version=1, deleted=False, payload=payload))
            # Verify payloads, counts and source bytes before committing registration.
            copied = db.execute(select(records)).mappings().all()
            expected = {(ids[k], f, i):encode(v) for k, f, i, v in rows}
            actual = {(r['store_id'], r['family'], r['record_id']):r['payload'] for r in copied}
            if actual != expected or inspect_files(root)[2] != hashes:
                raise TransferError('导入核对失败或源文件发生变化，事务已中止')
    except TransferError:
        raise
    except Exception:
        raise TransferError('导入未确认成功；请只读核对数据库状态。未提交事务会回滚，旧 JSON 已保留') from None
    return {'mode':'applied', 'records':{f:sum(row[1] == f for row in rows)
        for f in ('source', 'revision', 'narration')}, 'manifest_sha256':digest,
        'all_records_match':True, 'source_files_preserved':True, 'paid_generation_invoked':False}
