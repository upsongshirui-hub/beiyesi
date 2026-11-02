"""Offline, data-only logical backups. Never import the app or execute SQL dumps.

The source must be stopped: a database snapshot cannot freeze media files.
Restores reserve a new directory and an empty database. A failed or uncertain
restore keeps its incomplete marker; startup must refuse that directory.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from sqlalchemy import JSON, DateTime, create_engine, event, inspect, select
from sqlalchemy.engine import make_url

from .database_transfer import (TransferError, _normalize, _rows, _schema, _signature, _strict_json,
                                expected_metadata, readonly_source, source_plan, upgrade)

INCOMPLETE = '.restore-incomplete'
REVIEW = '.restore-review-required'
MAX_MANIFEST = 64 * 1024 * 1024
MAX_ROW = 128 * 1024 * 1024
DEFAULT_MAX_BYTES = 100 * 1024**3
RESERVED = {'con','prn','aux','nul','conin$','conout$',
            *(f'{prefix}{i}' for prefix in ('com','lpt') for i in '123456789¹²³')}


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode()


def safe_name(value):
    if not isinstance(value, str) or not value or '\\' in value or '\x00' in value:
        raise TransferError('归档路径无效')
    path = PurePosixPath(value)
    if not path.parts or path.is_absolute() or path.as_posix() != value:
        raise TransferError('归档路径必须为规范相对路径')
    for part in path.parts:
        if (part in {'.','..'} or part.endswith((' ','.')) or re.search(r'[\x00-\x1f<>:"|?*]', part)
                or part.split('.')[0].casefold() in RESERVED):
            raise TransferError('归档路径不兼容或可能越过目标目录')
    return value


def _regular(path):
    value = path.lstat()
    if stat.S_ISLNK(value.st_mode) or getattr(value, 'st_file_attributes', 0) & 0x400:
        raise TransferError('数据目录含符号链接或重解析点；请先整理独立的完整副本')
    if not (stat.S_ISREG(value.st_mode) or stat.S_ISDIR(value.st_mode)):
        raise TransferError('数据目录包含特殊文件')
    return value


def _inventory(root, excluded=()):
    root = Path(root).absolute()
    if not root.is_dir():
        raise TransferError('数据目录不存在')
    _regular(root)
    excluded = set(excluded)
    files, directories, aliases = {}, [], set()
    for directory, names, children in os.walk(root, followlinks=False):
        for name in sorted(names+children):
            path = Path(directory)/name
            relative = path.relative_to(root).as_posix()
            if relative in excluded:
                continue
            safe_name(relative)
            value = _regular(path)
            key = relative.casefold()
            if key in aliases:
                raise TransferError('数据文件存在大小写别名，无法跨系统完整恢复')
            aliases.add(key)
            if stat.S_ISDIR(value.st_mode):
                directories.append(relative)
            else:
                files[relative] = {'bytes':value.st_size, 'mtime_ns':value.st_mtime_ns,
                                   'executable':bool(value.st_mode & 0o111)}
    return files, sorted(directories)


def _sqlite_path(url):
    parsed = make_url(url)
    if parsed.get_backend_name() != 'sqlite':
        return None
    if not parsed.database or parsed.database == ':memory:' or parsed.query:
        raise TransferError('SQLite 必须指向现有文件，不接受内存库或 URI 参数')
    return Path(parsed.database).absolute()


@contextmanager
def source_database(url):
    path = _sqlite_path(url)
    if path:
        with readonly_source(path) as db:
            yield db
        return
    if make_url(url).get_backend_name() != 'postgresql':
        raise TransferError('仅支持 SQLite 或 PostgreSQL')
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.connect().execution_options(isolation_level='REPEATABLE READ') as db:
            with db.begin():
                db.exec_driver_sql('SET TRANSACTION READ ONLY')
                _postgres_schemas(db, empty=False)
                yield db
    finally:
        engine.dispose()


def _postgres_schemas(db, *, empty):
    inspector = inspect(db)
    for name in inspector.get_schema_names():
        if name == 'information_schema' or name.startswith('pg_'):
            continue
        tables = inspector.get_table_names(schema=name)
        views = inspector.get_view_names(schema=name) or inspector.get_materialized_view_names(schema=name)
        if views or tables and (empty or name != 'public'):
            raise TransferError('PostgreSQL 目标必须为空；备份源只支持当前 public 业务结构')


def _excluded_database(root, url):
    path = _sqlite_path(url)
    if path and path.resolve().is_relative_to(root.resolve()):
        name = path.resolve().relative_to(root.resolve()).as_posix()
        return {name, name+'-wal', name+'-shm', name+'-journal'}
    return set()


def _signatures(hashes):
    return {name:{'rows':len(rows), 'sha256':hashlib.sha256(b''.join(sorted(rows))).hexdigest()}
            for name, rows in hashes.items()}


def backup(url, data_root, *, output=None, apply=False):
    root = Path(data_root).absolute()
    if (root/INCOMPLETE).exists():
        raise TransferError('该目录的恢复尚未确认完成')
    excluded = _excluded_database(root, url) | {REVIEW}
    files, directories = _inventory(root, excluded)
    if 'materials' not in directories:
        raise TransferError('数据目录缺少 materials，请提供完整 backend/data 布局')
    temporary = None
    archive = None
    if apply:
        output = Path(output).absolute()
        if output.exists() or output.is_symlink() or output.resolve().is_relative_to(root.resolve()):
            raise TransferError('备份输出必须为数据目录之外的新文件')
        if not output.parent.is_dir():
            raise TransferError('备份输出父目录必须已存在')
    try:
        with source_database(url) as db:
            metadata, plan = source_plan(db, root)
            if apply:
                descriptor, name = tempfile.mkstemp(prefix='.bayes-backup-', suffix='.part', dir=output.parent)
                os.close(descriptor)
                temporary = Path(name)
                archive = ZipFile(temporary, 'w', ZIP_DEFLATED, allowZip64=True)
            hashes = {name:[] for name in metadata.tables}
            database_hash = hashlib.sha256()
            database_bytes = 0
            writer = archive.open('database.jsonl', 'w', force_zip64=True) if archive else None
            try:
                for table in metadata.sorted_tables:
                    for _, raw in _rows(db, table, source=db.dialect.name == 'sqlite'):
                        row = _strict_json(raw.decode())
                        if table.name == 'generation_worker':
                            row['seen'] = 0.0  # A restored worker must send a new heartbeat.
                        hashes[table.name].append(hashlib.sha256(encoded(row)).digest())
                        line = encoded({'table':table.name, 'row':row})+b'\n'
                        database_hash.update(line)
                        database_bytes += len(line)
                        if writer:
                            writer.write(line)
            finally:
                if writer:
                    writer.close()
            manifest = {'format':'bayes-site-backup', 'version':1,
                'created_at':datetime.now(timezone.utc).isoformat(), 'source_database':db.dialect.name,
                'include_generation_tables':plan['include_generation_tables'],
                'include_document_tables':plan['include_document_tables'],
                'narration_auto_storage':plan['narration_auto_storage'],
                'worker_heartbeats_reset':True, 'files':{}, 'directories':directories,
                'database':{'bytes':database_bytes, 'sha256':database_hash.hexdigest(), 'tables':_signatures(hashes)}}
            if apply:
                for relative, attributes in sorted(files.items()):
                    digest = hashlib.sha256()
                    total = 0
                    with (root/relative).open('rb') as source, archive.open('data/'+relative, 'w', force_zip64=True) as target:
                        while block := source.read(1024*1024):
                            digest.update(block)
                            target.write(block)
                            total += len(block)
                    if total != attributes['bytes']:
                        raise TransferError('备份期间文件大小发生变化，请停止全部写入后重试')
                    manifest['files'][relative] = {**attributes, 'sha256':digest.hexdigest()}
                if _inventory(root, excluded) != (files, directories):
                    raise TransferError('备份期间文件集合或时间发生变化，请停止全部写入后重试')
                archive.writestr('manifest.json', encoded(manifest))
                archive.close()
                archive = None
                # Read back every byte and schema/canonical row signature before publication.
                verify(temporary)
                os.link(temporary, output)  # Fail if another backup already owns this name.
            return {'mode':'backed_up' if apply else 'check', 'files':len(files),
                'file_bytes':sum(v['bytes'] for v in files.values()), 'tables':manifest['database']['tables'],
                'source_database':db.dialect.name, 'source_read_only':True,
                'worker_heartbeats_reset_on_restore':True, 'private_data_included':apply,
                'paid_generation_invoked':False}
    finally:
        if archive:
            archive.close()
        if temporary:
            temporary.unlink(missing_ok=True)


def _manifest(archive, max_bytes):
    members = archive.infolist()
    if len(members) > 500_000 or sum(m.file_size for m in members) > max_bytes:
        raise TransferError('归档展开大小或条目数超过限制')
    names, aliases = set(), set()
    for member in members:
        safe_name(member.filename)
        key = member.filename.casefold()
        mode = member.external_attr >> 16
        if key in aliases or member.is_dir() or member.flag_bits & 1 or stat.S_ISLNK(mode):
            raise TransferError('归档含重复项、链接、目录条目或加密条目')
        if stat.S_IFMT(mode) not in {0, stat.S_IFREG}:
            raise TransferError('归档包含特殊文件')
        names.add(member.filename)
        aliases.add(key)
    if 'manifest.json' not in names or archive.getinfo('manifest.json').file_size > MAX_MANIFEST:
        raise TransferError('备份清单缺失或过大')
    value = _strict_json(archive.read('manifest.json').decode('utf-8'))
    if value.get('format') != 'bayes-site-backup' or value.get('version') != 1:
        raise TransferError('不支持的备份格式')
    if not isinstance(value.get('files'), dict) or not isinstance(value.get('directories'), list):
        raise TransferError('备份文件清单无效')
    if type(value.get('include_generation_tables')) is not bool or type(value.get('include_document_tables')) is not bool:
        raise TransferError('备份结构标记无效')
    if value.get('narration_auto_storage', 'json') not in {'json', 'database'}:
        raise TransferError('备份讲解偏好存储模式无效')
    if value.get('narration_auto_storage') == 'database' and not value['include_document_tables']:
        raise TransferError('讲解偏好数据库模式缺少文档表')
    directories, paths = set(), set()
    for name in [*value['directories'], *value['files']]:
        safe_name(name)
        key = name.casefold()
        if PurePosixPath(name).parts[0].casefold() in {INCOMPLETE, REVIEW}:
            raise TransferError('归档不能包含恢复控制文件')
        if key in paths:
            raise TransferError('清单包含路径别名')
        paths.add(key)
    directories.update(value['directories'])
    if 'materials' not in directories:
        raise TransferError('备份缺少材料目录')
    for name in [*directories, *value['files']]:
        for parent in PurePosixPath(name).parents:
            if parent.as_posix() != '.' and parent.as_posix() not in directories:
                raise TransferError('清单父目录缺失或与文件冲突')
    if names != {'manifest.json','database.jsonl',*('data/'+name for name in value['files'])}:
        raise TransferError('归档条目与清单不一致')
    for name, row in value['files'].items():
        if (not isinstance(row, dict) or type(row.get('bytes')) is not int or row['bytes'] < 0
                or type(row.get('mtime_ns')) is not int or type(row.get('executable')) is not bool):
            raise TransferError('文件属性无效')
        if archive.getinfo('data/'+name).file_size != row['bytes']:
            raise TransferError('文件大小与清单不一致')
    database = value['database']
    if archive.getinfo('database.jsonl').file_size != database['bytes']:
        raise TransferError('数据库归档大小与清单不一致')
    expected = expected_metadata(value['include_generation_tables'], value['include_document_tables'])
    if set(database['tables']) != set(expected.tables):
        raise TransferError('备份数据库结构与当前版本不兼容')
    return value, expected


def _database_rows(archive, manifest, metadata):
    order = {table.name:i for i, table in enumerate(metadata.sorted_tables)}
    hashes = {name:[] for name in metadata.tables}
    previous = -1
    digest = hashlib.sha256()
    with archive.open('database.jsonl') as source:
        while line := source.readline(MAX_ROW+1):
            if len(line) > MAX_ROW:
                raise TransferError('单条数据库记录超过恢复限制')
            digest.update(line)
            item = _strict_json(line.decode('utf-8'))
            name = item['table']
            if name not in order or order[name] < previous:
                raise TransferError('数据库条目未知或外键恢复顺序无效')
            previous = order[name]
            row = item['row']
            table = metadata.tables[name]
            if set(row) != set(table.c.keys()):
                raise TransferError('数据库字段与当前完整结构不一致')
            hashes[name].append(hashlib.sha256(encoded(row)).digest())
            values = {}
            for column in table.c:
                value = row[column.name]
                if isinstance(column.type, JSON):
                    if (not isinstance(value, dict) or set(value) != {'sql_null','value'}
                            or type(value['sql_null']) is not bool or value['sql_null'] and value['value'] is not None):
                        raise TransferError('JSON 空值标记无效')
                    values[column.name] = None if value['sql_null'] else JSON.NULL if value['value'] is None else value['value']
                else:
                    values[column.name] = _normalize(value, column)
            yield name, values
    if digest.hexdigest() != manifest['database']['sha256'] or _signatures(hashes) != manifest['database']['tables']:
        raise TransferError('数据库内容与清单摘要不一致')


def _copy_checked(source, target, expected):
    digest = hashlib.sha256()
    total = 0
    while block := source.read(1024*1024):
        digest.update(block)
        total += len(block)
        if total > expected['bytes']:
            raise TransferError('文件实际大小超出清单')
        if target:
            target.write(block)
    if total != expected['bytes'] or digest.hexdigest() != expected['sha256']:
        raise TransferError('文件校验失败')


def verify(path, *, max_bytes=DEFAULT_MAX_BYTES):
    with ZipFile(path) as archive:
        manifest, metadata = _manifest(archive, max_bytes)
        for _ in _database_rows(archive, manifest, metadata):
            pass
        for name, value in manifest['files'].items():
            with archive.open('data/'+name) as source:
                _copy_checked(source, None, value)
    return {'mode':'verified', 'files':len(manifest['files']), 'tables':len(metadata.tables),
            'all_checksums_match':True, 'paid_generation_invoked':False}


def _engine(url):
    engine = create_engine(url, hide_parameters=True)
    if engine.dialect.name == 'sqlite':
        @event.listens_for(engine, 'connect')
        def configure(dbapi, _):
            dbapi.execute('PRAGMA foreign_keys=ON')
    return engine


def _assert_database(db, manifest, root):
    _, actual = source_plan(db, root)
    if (actual['tables'] != manifest['database']['tables']
            or actual['narration_auto_storage'] != manifest.get('narration_auto_storage', 'json')):
        raise TransferError('恢复后的数据库行数或摘要不一致')


def restore(path, destination, *, target_url=None, apply=False, max_bytes=DEFAULT_MAX_BYTES):
    verify(path, max_bytes=max_bytes)
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise TransferError('还原只能使用父目录已存在的全新数据目录，不覆盖旧站')
    data_root = destination/'data'
    url = target_url or 'sqlite:///'+(destination/'database.sqlite').as_posix()
    parsed = make_url(url)
    if target_url and parsed.get_backend_name() != 'postgresql':
        raise TransferError('外部还原目标仅支持独立空 PostgreSQL；SQLite 在新目录自动创建')
    if not apply:
        if target_url:
            with source_database(target_url) as db:
                _postgres_schemas(db, empty=True)
        return {'mode':'restore_check', 'destination_is_new':True, 'target_database':parsed.get_backend_name(),
                'writes_performed':False, 'paid_generation_invoked':False}
    engine = _engine(url)
    destination.mkdir(mode=0o700)
    data_root.mkdir(mode=0o700)
    (data_root/INCOMPLETE).write_text('Restore not confirmed complete; do not start this site.\n', encoding='utf-8')
    try:
        with ZipFile(path) as archive:
            manifest, metadata = _manifest(archive, max_bytes)
            if any(name in manifest['files'] or name in manifest['directories'] for name in (INCOMPLETE, REVIEW)):
                raise TransferError('归档含恢复保留路径，不能覆盖恢复状态')
            for name in sorted(manifest['directories'], key=lambda v:(len(PurePosixPath(v).parts), v)):
                (data_root/name).mkdir(mode=0o700)
            for name, value in manifest['files'].items():
                target = data_root/name
                with target.open('xb') as stream, archive.open('data/'+name) as source:
                    _copy_checked(source, stream, value)
                target.chmod(0o700 if value['executable'] else 0o600)
                os.utime(target, ns=(value['mtime_ns'],value['mtime_ns']))
            guard = {'version':1, 'database':_database_identity(url, destination),
                     'document_storage':'database' if manifest['include_document_tables'] else 'json',
                     'narration_auto_storage':manifest.get('narration_auto_storage', 'json'),
                     'generation_execution':'worker' if manifest['include_generation_tables'] else 'embedded'}
            (data_root/REVIEW).write_bytes(encoded(guard))
            (data_root/REVIEW).chmod(0o600)
            with engine.connect() as db:
                if engine.dialect.name == 'sqlite':
                    db.exec_driver_sql('BEGIN IMMEDIATE')
                else:
                    db.begin()
                    db.exec_driver_sql('SELECT pg_advisory_xact_lock(7328104201103)')
                    _postgres_schemas(db, empty=True)
                try:
                    upgrade(db)
                    if manifest['include_generation_tables']:
                        from .generation_queue import metadata as queue_metadata
                        queue_metadata.create_all(db)
                    if manifest['include_document_tables']:
                        from .document_repository import metadata as document_metadata
                        document_metadata.create_all(db)
                    destination_metadata = _schema(db)
                    db.execute(destination_metadata.tables['alembic_version'].delete())
                    for table in destination_metadata.tables.values():
                        for column in table.c:
                            if isinstance(column.type, JSON):
                                column.type.none_as_null = True
                    for name, row in _database_rows(archive, manifest, metadata):
                        db.execute(destination_metadata.tables[name].insert().values(**row))
                    _assert_database(db, manifest, data_root)
                    _check_files(data_root, manifest)
                    db.commit()
                except BaseException:
                    db.rollback()
                    raise
            # Only a confirmed commit and complete read-back opens the startup gate.
            _check_files(data_root, manifest)
            (data_root/INCOMPLETE).unlink()
    except Exception:
        raise TransferError('还原未确认完成；请核对新目录和目标数据库，保留恢复未完成标记，勿覆盖旧站或合并重试') from None
    finally:
        engine.dispose()
    return {'mode':'restored', 'target_database':parsed.get_backend_name(), 'data_directory':str(data_root),
            'sqlite_database':str(destination/'database.sqlite') if not target_url else None, 'all_checksums_match':True,
            'document_storage':guard['document_storage'], 'generation_execution':guard['generation_execution'],
            'narration_auto_storage':guard['narration_auto_storage'],
            'automatic_recovery_disabled':True, 'existing_site_overwritten':False, 'paid_generation_invoked':False}


def _check_files(root, manifest):
    actual, directories = _inventory(root, {INCOMPLETE, REVIEW})
    if set(actual) != set(manifest['files']) or directories != sorted(manifest['directories']):
        raise TransferError('恢复后的文件或目录集合与清单不一致')
    for name, expected in manifest['files'].items():
        path = root/name
        _regular(path)
        with path.open('rb') as source:
            _copy_checked(source, None, expected)


def check_restored(path, destination, *, target_url=None, max_bytes=DEFAULT_MAX_BYTES):
    verify(path, max_bytes=max_bytes)
    destination = Path(destination).absolute()
    root = destination/'data'
    with ZipFile(path) as archive:
        manifest, _ = _manifest(archive, max_bytes)
    _check_files(root, manifest)
    url = target_url or 'sqlite:///'+(destination/'database.sqlite').as_posix()
    guard = _review_value(root)
    guard.setdefault('narration_auto_storage', 'json')  # Previously restored v1 archives.
    expected_guard = {'version':1, 'database':_database_identity(url, destination),
        'document_storage':'database' if manifest['include_document_tables'] else 'json',
        'narration_auto_storage':manifest.get('narration_auto_storage', 'json'),
        'generation_execution':'worker' if manifest['include_generation_tables'] else 'embedded'}
    if guard != expected_guard:
        raise TransferError('恢复控制文件与数据库或运行模式不一致')
    with source_database(url) as db:
        _assert_database(db, manifest, root)
    return {'mode':'restored_verified', 'all_checksums_match':True,
            'incomplete_marker_present':(root/INCOMPLETE).exists(),
            'automatic_recovery_disabled':(root/REVIEW).exists(), 'paid_generation_invoked':False}


def _database_identity(url, restore_root):
    parsed = make_url(url)
    if parsed.get_backend_name() == 'sqlite':
        return {'backend':'sqlite', 'file':Path(parsed.database).resolve().relative_to(restore_root.resolve()).as_posix()}
    address = [parsed.host, parsed.port, parsed.database, dict(parsed.query)]
    return {'backend':'postgresql', 'address_sha256':hashlib.sha256(encoded(address)).hexdigest()}


def guard_startup(settings):
    """A restored directory must not start with a stale database or JSON mode."""
    root = control_root(settings)
    if root is None:
        return
    _regular(root)
    if (root/INCOMPLETE).exists() or (root/INCOMPLETE).is_symlink():
        raise ValueError('Restore incomplete: verify database and files before starting this site')
    value = _review_value(root)
    if value.get('version') != 1 or value['database'] != _database_identity(settings.database_url, root.parent):
        raise ValueError('Restored site database does not match; configure DATABASE_URL explicitly')
    if settings.document_storage != value['document_storage'] or settings.generation_execution != value['generation_execution']:
        raise ValueError('Restored site storage/execution mode does not match its backup')
    if getattr(settings, 'narration_auto_storage', 'json') != value.get('narration_auto_storage', 'json'):
        raise ValueError('Restored site narration preference mode does not match its backup')
    for configured, expected in ((settings.qmd_storage_dir,'materials'),
                                 (settings.media_storage_dir,'media'),(settings.ocr_queue_dir,'ocr-queue')):
        if Path(configured).resolve() != root/expected:
            raise ValueError('Restored site material/media/OCR paths must use its own data directory')


def _review_value(root):
    try:
        _regular(root/REVIEW)
        if (root/REVIEW).stat().st_size > 4096:
            raise TransferError('恢复控制文件过大')
        value = _strict_json((root/REVIEW).read_text(encoding='utf-8'))
        if not isinstance(value, dict):
            raise TransferError('恢复控制文件无效')
        return value
    except (OSError,ValueError):
        raise TransferError('恢复控制文件缺失、损坏或类型不合法') from None


def control_root(settings):
    """Find controls above nested material paths; also locate SQLite restore root."""
    candidates = [Path(settings.qmd_storage_dir).absolute()]
    parsed = make_url(settings.database_url)
    if parsed.get_backend_name() == 'sqlite' and parsed.database and parsed.database != ':memory:':
        candidates.append(Path(parsed.database).absolute().parent/'data')
    for candidate in candidates:
        for root in (candidate, *candidate.parents):
            if any((root/name).exists() or (root/name).is_symlink() for name in (INCOMPLETE,REVIEW)):
                return root.resolve()
    return None
