import os
from alembic import context
from app.db import Base, make_engine
from app.config import DATABASE_URL

url = os.getenv("MIGRATION_DATABASE_URL") or DATABASE_URL
if url.startswith(("postgresql://", "postgres://")):
    url = url.replace("postgres://", "postgresql+psycopg://", 1).replace("postgresql://", "postgresql+psycopg://", 1)
if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with make_engine(url).connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
