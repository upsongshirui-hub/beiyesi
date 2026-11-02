from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


def configure_database(app, settings):
    from .env_compat import migrate_legacy_database
    settings.database_url = migrate_legacy_database(settings.database_url)
    kwargs = {}
    if settings.database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        if ":memory:" in settings.database_url:
            kwargs["poolclass"] = StaticPool
    engine = create_engine(settings.database_url, **kwargs)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def sqlite_config(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=30000")
            # Course snapshots can exceed SQLite's sorter cache. Some Windows
            # launch environments have an unusable OS temp directory; keep
            # temporary sort tables in memory so course lists remain readable.
            # Persistent course/account data still stays in the database file.
            connection.execute("PRAGMA temp_store=MEMORY")
    app.state.engine = engine
    app.state.session_factory = sessionmaker(engine, expire_on_commit=False)


def request_session(request):
    with request.app.state.session_factory() as session:
        request.state.database_session = session
        if getattr(request.app.state.settings, 'document_storage', 'json') == 'database':
            @event.listens_for(session, 'before_flush')
            def note_flush(db, *_):
                db.info['document_business_write'] = True
            @event.listens_for(session, 'do_orm_execute')
            def note_execute(state):
                if state.is_insert or state.is_update or state.is_delete:
                    session.info['document_business_write'] = True
            @event.listens_for(session, 'after_transaction_end')
            def clear_write(db, transaction):
                if transaction.parent is None:
                    db.info.pop('document_business_write', None)
        try:
            if request.method not in {"GET", "HEAD", "OPTIONS"} and session.bind.dialect.name == "sqlite":
                session.execute(text("BEGIN IMMEDIATE"))
            yield session
        finally:
            session.rollback()

