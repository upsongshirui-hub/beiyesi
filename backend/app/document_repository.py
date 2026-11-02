"""Optional database metadata; uploaded bytes, audio and task files stay on disk.

Enable only after the explicit stopped import. Reads are detached; writes use
compare-and-swap. No cache or automatic import can overwrite a newer version.
"""
from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
from uuid import uuid4

from sqlalchemy import Boolean, Column, ForeignKey, Integer, JSON, MetaData, String, Table, select
from sqlalchemy.exc import IntegrityError

from .core import AppError

metadata = MetaData()
stores = Table('document_store', metadata,
    Column('store_id', String(32), primary_key=True),
    Column('kind', String(20), nullable=False),
    Column('manifest_sha256', String(64), nullable=False))
records = Table('document_record', metadata,
    Column('store_id', String(32), ForeignKey('document_store.store_id'), primary_key=True),
    Column('family', String(20), primary_key=True),
    Column('record_id', String(120), primary_key=True),
    Column('version', Integer, nullable=False),
    Column('deleted', Boolean, nullable=False),
    Column('payload', JSON, nullable=False))


class Record(dict):
    """The CAS token is an attribute, never a serialized lesson/API field."""
    def __init__(self, value=(), *, version=0):
        super().__init__(value)
        self.version = version


def copy_record(value):
    return Record(deepcopy(dict(value)), version=value.version) if isinstance(value, Record) else deepcopy(value)


def adopt_record(target, value):
    target.clear()
    target.update(value)
    if isinstance(target, Record):
        target.version = value.version


def encode(value):
    from pydantic import BaseModel
    def convert(item):
        if isinstance(item, BaseModel):
            return item.model_dump(mode='json')
        if isinstance(item, Path):
            return str(item)
        raise TypeError(type(item).__name__)
    return json.loads(json.dumps(value, ensure_ascii=False, default=convert, allow_nan=False))


def identity(root, *, create=False):
    root = Path(root)
    marker = root / '.document-store-id'
    if create and not marker.exists():
        root.mkdir(parents=True, exist_ok=True)
        temporary = root / ('.document-store-id-' + uuid4().hex + '.tmp')
        try:
            with temporary.open('x', encoding='ascii') as handle:
                handle.write(uuid4().hex + '\n')
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(temporary, marker)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)
    if not marker.exists():
        return None
    if marker.is_symlink():
        raise ValueError('Document storage marker cannot be a symlink')
    value = marker.read_text(encoding='ascii').strip()
    if len(value) != 32 or any(c not in '0123456789abcdef' for c in value):
        raise ValueError('Invalid document storage identity')
    return value


def conflict():
    return AppError(409, 'DOCUMENT_CONFLICT', '内容已更新或删除，请刷新后再操作；本次未覆盖新版本')


class DocumentRepository:
    def __init__(self, engine):
        self.engine = engine

    @contextmanager
    def transaction(self):
        with self.engine.connect() as db:
            if self.engine.dialect.name == 'sqlite':
                db.exec_driver_sql('BEGIN IMMEDIATE')
            else:
                db.begin()
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def bind(self, root, kind):
        store_id = identity(root)
        if not store_id:
            raise ValueError('Document database mode requires tools/migrate_documents.py --apply first')
        with self.engine.connect() as db:
            row = db.execute(select(stores).where(stores.c.store_id == store_id)).mappings().first()
        if row is None or row['kind'] != kind:
            raise ValueError('Document directory is not registered in this database; do not re-import old JSON')
        return Collection(self, store_id)


class Collection:
    def __init__(self, repository, store_id):
        self.repository, self.store_id = repository, store_id

    def _key(self, family, record_id):
        return (records.c.store_id == self.store_id, records.c.family == family,
                records.c.record_id == record_id)

    def get(self, family, record_id):
        with self.repository.engine.connect() as db:
            row = db.execute(select(records).where(*self._key(family, record_id),
                                                   records.c.deleted.is_(False))).mappings().first()
        return Record(row['payload'], version=row['version']) if row else None

    def list(self, family):
        with self.repository.engine.connect() as db:
            rows = db.execute(select(records).where(records.c.store_id == self.store_id,
                records.c.family == family, records.c.deleted.is_(False))).mappings().all()
        return [Record(row['payload'], version=row['version']) for row in rows]

    def _save(self, db, family, record_id, value):
        version = value.version if isinstance(value, Record) else 0
        payload = encode(value)
        if not version:
            try:
                db.execute(records.insert().values(store_id=self.store_id, family=family,
                    record_id=record_id, version=1, deleted=False, payload=payload))
            except IntegrityError:
                raise conflict() from None
        else:
            result = db.execute(records.update().where(*self._key(family, record_id),
                records.c.version == version, records.c.deleted.is_(False)).values(payload=payload, version=version+1))
            if result.rowcount != 1:
                raise conflict()
        return version+1

    def save(self, family, record_id, value):
        with self.repository.transaction() as db:
            version = self._save(db, family, record_id, value)
        if isinstance(value, Record):
            value.version = version
            return value
        return Record(value, version=version)

    def revision(self, source_id, value, snapshot):
        """Immutable revision and its new source head commit or roll back together."""
        with self.repository.transaction() as db:
            self._save(db, 'revision', snapshot['revision_id'], snapshot)
            version = self._save(db, 'source', source_id, value)
        value.version = version

    def delete(self, family, record_id, value):
        if not isinstance(value, Record) or not value.version:
            raise conflict()
        with self.repository.transaction() as db:
            result = db.execute(records.update().where(*self._key(family, record_id),
                records.c.version == value.version, records.c.deleted.is_(False))
                .values(deleted=True, version=value.version+1))
            if result.rowcount != 1:
                raise conflict()


def release_document_auth_read(request):
    """Release a clean auth transaction before an independent metadata write.

    SQLite write requests hold BEGIN IMMEDIATE. Never commit pending business
    changes here: their original route owns the audit/publication transaction.
    """
    if getattr(request.app.state.settings, 'document_storage', 'json') != 'database':
        return
    db = getattr(getattr(request, 'state', None), 'database_session', None)
    if db is not None and not getattr(request.state, 'document_auth_read_released', False):
        if db.new or db.dirty or db.deleted or db.info.get('document_business_write'):
            raise RuntimeError('Release document authentication before business writes')
        if db.in_transaction():
            db.commit()  # expire_on_commit=False retains the authenticated identity.
        request.state.document_auth_read_released = True


def narration_store_for(app):
    store = getattr(app.state, 'narration_store', None)
    if store is None:
        from .narration_store import NarrationStore
        root = Path(app.state.settings.qmd_storage_dir).parent / 'narration'
        repository = getattr(app.state, 'document_repository', None)
        collection = repository.bind(root, 'narration') if repository else None
        store = NarrationStore(root, collection=collection, load_jobs=app.state.settings.process_role != 'worker')
        app.state.narration_store = store
    return store
