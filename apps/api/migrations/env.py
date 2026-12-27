from alembic import context
from sqlalchemy import create_engine

from app.core.config import settings

# Migrations run as the owner role; the app role never runs DDL (DATA_MODEL §2.4).
engine = create_engine(settings.migration_database_url)

with engine.begin() as conn:
    context.configure(connection=conn)
    with context.begin_transaction():
        context.run_migrations()
