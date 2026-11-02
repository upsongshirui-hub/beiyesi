"""Explicitly imported narration preferences and append-only automatic-redo events.

The existing document tables are reused. Import state is authoritative: callers
must never silently fall back to the preserved JSON after the stopped import.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from sqlalchemy import inspect, select

from .database_transfer import TransferError
from .document_repository import DocumentRepository, encode, records, stores

PREF_FAMILY = 'narration_pref'
EVENT_FAMILY = 'narration_auto_event'
STATE_FAMILY = 'narration_auto_state'
STATE_ID = 'import_v1'
FAMILIES = (PREF_FAMILY, EVENT_FAMILY, STATE_FAMILY)
STATE_KEYS = {'format_version', 'manifest_sha256', 'initial_preference_count', 'initial_event_count'}


def _invalid():
    return TransferError('讲解自动重做存储状态无效；请核对完整数据库备份，不要回切旧 JSON')


def _text(value):
    return isinstance(value, str) and bool(value) and '\x00' not in value


def preference_id(tenant_id, owner_id):
    if not _text(tenant_id) or not _text(owner_id):
        raise _invalid()
    raw = json.dumps([tenant_id, owner_id], ensure_ascii=True, separators=(',', ':')).encode()
    return 'pref_' + hashlib.sha256(raw).hexdigest()


def event_id(sequence):
    if type(sequence) is not int or not 1 <= sequence < 10**20:
        raise _invalid()
    return f'event_{sequence:020d}'


def _timestamp(value, *, nullable=False):
    if nullable and value is None:
        return
    if not _text(value):
        raise _invalid()
    try:
        datetime.fromisoformat(value)
    except (ValueError, OverflowError):
        raise _invalid() from None


def validate_preference(value):
    if (not isinstance(value, dict) or not _text(value.get('tenant_id'))
            or not _text(value.get('owner_id')) or type(value.get('auto_redo')) is not bool):
        raise _invalid()
    _timestamp(value.get('updated_at'), nullable=True)
    return value


def validate_event(value):
    if not isinstance(value, dict) or any(not _text(value.get(key)) for key in
            ('tenant_id', 'owner_id', 'source_document_id')):
        raise _invalid()
    _timestamp(value.get('at'))
    if type(value.get('auto_redo')) is not bool:
        raise _invalid()
    for key in ('section_block_ids', 'scheduled_jobs'):
        if not isinstance(value.get(key), list) or any(not _text(item) for item in value[key]):
            raise _invalid()
    if 'sections' in value and (not isinstance(value['sections'], list)
            or any(not isinstance(item, dict) for item in value['sections'])):
        raise _invalid()
    return value


def validate_state(row):
    value = row['payload']
    if (row['record_id'] != STATE_ID or row['family'] != STATE_FAMILY or row['deleted']
            or type(row['version']) is not int or row['version'] < 1
            or not isinstance(value, dict) or set(value) != STATE_KEYS
            or type(value.get('format_version')) is not int or value['format_version'] != 1):
        raise _invalid()
    digest = value.get('manifest_sha256')
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        raise _invalid()
    for key in ('initial_preference_count', 'initial_event_count'):
        if type(value.get(key)) is not int or value[key] < 0:
            raise _invalid()
    event_id(value['initial_event_count'] + row['version'])
    return value


def storage_mode(db):
    """Derive the mode from DB import state, including empty imports.

    This also rejects partial/corrupt auxiliary records during startup, migration
    and backup. It performs no schema creation and does not load application code.
    """
    names = set(inspect(db).get_table_names())
    present = names & {records.name, stores.name}
    if not present:
        return 'json'
    if present != {records.name, stores.name}:
        raise _invalid()
    auxiliary = db.execute(select(records).where(records.c.family.in_(FAMILIES))).mappings().all()
    if not auxiliary:
        return 'json'
    states = [row for row in auxiliary if row['family'] == STATE_FAMILY]
    if len(states) != 1:
        raise _invalid()
    state = states[0]
    value = validate_state(state)
    kind = db.execute(select(stores.c.kind).where(stores.c.store_id == state['store_id'])).scalar()
    if kind != 'narration':
        raise _invalid()
    sequences = set()
    preference_count = 0
    for row in auxiliary:
        if row['store_id'] != state['store_id'] or row['deleted'] or row['version'] < 1:
            raise _invalid()
        if row['family'] == PREF_FAMILY:
            item = validate_preference(row['payload'])
            if row['record_id'] != preference_id(item['tenant_id'], item['owner_id']):
                raise _invalid()
            preference_count += 1
        elif row['family'] == EVENT_FAMILY:
            item = row['payload']
            if not isinstance(item, dict) or set(item) != {'sequence', 'event'}:
                raise _invalid()
            sequence = item['sequence']
            if row['record_id'] != event_id(sequence) or sequence in sequences or row['version'] != 1:
                raise _invalid()
            validate_event(item['event'])
            sequences.add(sequence)
    count = value['initial_event_count'] + state['version'] - 1
    if (len(sequences) != count or sequences and (min(sequences) != 1 or max(sequences) != count)
            or preference_count < value['initial_preference_count']):
        raise _invalid()
    return 'database'


class NarrationAutoRepository:
    def __init__(self, collection):
        self.collection = collection
        self.repository = collection.repository
        self.store_id = collection.store_id
        with self.repository.engine.connect() as db:
            if storage_mode(db) != 'database':
                raise _invalid()
            self._state(db)

    def _key(self, family, record_id):
        return (records.c.store_id == self.store_id, records.c.family == family,
                records.c.record_id == record_id)

    def _state(self, db, *, lock=False):
        statement = select(records).where(*self._key(STATE_FAMILY, STATE_ID))
        if lock:
            statement = statement.with_for_update()
        row = db.execute(statement).mappings().first()
        if row is None:
            raise _invalid()
        validate_state(row)
        return row

    def read_preferences(self, actor):
        key = preference_id(actor.tenant_id, actor.id)
        with self.repository.engine.connect() as db:
            row = db.execute(select(records).where(*self._key(PREF_FAMILY, key))).mappings().first()
        if row is None:
            return {'auto_redo': True, 'updated_at': None}
        value = validate_preference(row['payload'])
        if row['deleted'] or (value['tenant_id'], value['owner_id']) != (actor.tenant_id, actor.id):
            raise _invalid()
        return {'auto_redo': value['auto_redo'], 'updated_at': value.get('updated_at')}

    def write_preferences(self, actor, auto_redo):
        if type(auto_redo) is not bool:
            raise _invalid()
        value = {'tenant_id': actor.tenant_id, 'owner_id': actor.id, 'auto_redo': auto_redo,
                 'updated_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        validate_preference(value)
        with self.repository.transaction() as db:
            self._state(db)
            if db.dialect.name == 'sqlite':
                from sqlalchemy.dialects.sqlite import insert
            elif db.dialect.name == 'postgresql':
                from sqlalchemy.dialects.postgresql import insert
            else:
                raise _invalid()
            statement = insert(records).values(store_id=self.store_id, family=PREF_FAMILY,
                record_id=preference_id(actor.tenant_id, actor.id), version=1, deleted=False, payload=value)
            db.execute(statement.on_conflict_do_update(index_elements=[records.c.store_id,
                records.c.family, records.c.record_id], set_={'version': records.c.version+1,
                'deleted': False, 'payload': value}))
        return {'auto_redo': value['auto_redo'], 'updated_at': value['updated_at']}

    def read_events(self, limit=500):
        if type(limit) is not int or limit < 0:
            raise _invalid()
        if not limit:
            return []
        with self.repository.engine.connect() as db:
            values = db.execute(select(records).where(records.c.store_id == self.store_id,
                records.c.family == EVENT_FAMILY).order_by(records.c.record_id.desc()).limit(limit)).mappings().all()
        result = []
        for row in reversed(values):
            value = row['payload']
            if (row['deleted'] or not isinstance(value, dict) or set(value) != {'sequence', 'event'}
                    or row['record_id'] != event_id(value['sequence'])):
                raise _invalid()
            result.append(deepcopy(validate_event(value['event'])))
        return result

    def append_event(self, event):
        value = encode(validate_event(event))
        with self.repository.transaction() as db:
            state = self._state(db, lock=True)
            sequence = state['payload']['initial_event_count'] + state['version']
            db.execute(records.insert().values(store_id=self.store_id, family=EVENT_FAMILY,
                record_id=event_id(sequence), version=1, deleted=False,
                payload={'sequence': sequence, 'event': value}))
            changed = db.execute(records.update().where(*self._key(STATE_FAMILY, STATE_ID),
                records.c.version == state['version'], records.c.deleted.is_(False))
                .values(version=state['version']+1))
            if changed.rowcount != 1:
                raise _invalid()
        return event


def bind_for_app(app):
    """Check configuration against the imported truth before exposing routes."""
    settings = app.state.settings
    requested = getattr(settings, 'narration_auto_storage', 'json')
    if requested not in {'json', 'database'}:
        raise ValueError('Invalid JINKE_NARRATION_AUTO_STORAGE')
    with app.state.engine.connect() as db:
        actual = storage_mode(db)
    if requested != actual:
        raise ValueError('Narration automatic-redo mode does not match explicit import; do not use preserved JSON')
    app.state.narration_auto_repository = None
    if requested == 'database':
        if settings.document_storage != 'database':
            raise ValueError('Narration automatic-redo database mode requires document database mode')
        repository = getattr(app.state, 'document_repository', None) or DocumentRepository(app.state.engine)
        collection = repository.bind(Path(settings.qmd_storage_dir).parent/'narration', 'narration')
        app.state.narration_auto_repository = NarrationAutoRepository(collection)
    return app.state.narration_auto_repository
