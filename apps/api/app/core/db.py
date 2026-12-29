from sqlalchemy import create_engine

from app.core.config import settings

# Connects as the `app` role, which is subject to row-level security (DATA_MODEL §2.4).
engine = create_engine(settings.database_url, pool_pre_ping=True)
# The shared_writer role: writes common-bank rows only (ingestion of shared profiles).
shared_engine = create_engine(settings.shared_database_url, pool_pre_ping=True)
