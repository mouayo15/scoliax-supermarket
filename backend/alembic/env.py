from logging.config import fileConfig
import os
from sqlalchemy import create_engine, pool
from sqlalchemy.engine.url import URL
from alembic import context

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

from app.database import Base
from app.models import Store, Product, Price  # noqa: F401

target_metadata = Base.metadata

def _get_url():
    raw = os.environ.get("DATABASE_URL") or config.get_main_option("sqlalchemy.url", "")
    return raw

def run_migrations_offline():
    url = _get_url()
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = create_engine(_get_url(), poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
