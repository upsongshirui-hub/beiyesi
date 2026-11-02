from alembic import context
from sqlalchemy import create_engine

from app.config import Settings
from app.env_compat import migrate_legacy_database
from app.models import Base

config = context.config
target_metadata = Base.metadata
database_url = migrate_legacy_database(Settings().database_url) if not config.attributes.get("connection") else None

if context.is_offline_mode():
    context.configure(url=database_url, target_metadata=target_metadata, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()
else:
    def migrate(connection):
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    supplied = config.attributes.get("connection")
    if supplied is not None:
        # Offline transfer tools own one transaction, including schema creation.
        migrate(supplied)
    else:
        engine = create_engine(database_url)
        try:
            with engine.connect() as connection:
                migrate(connection)
        finally:
            engine.dispose()
