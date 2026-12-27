from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from redis import Redis
from sqlalchemy.engine import make_url

from app.core.config import settings


def _test_db(url: str) -> str:
    return make_url(url).set(database="app_test").render_as_string(hide_password=False)


# Point every engine at app_test before app.core.db is imported: the session fixture below
# drops and rebuilds the schema, so it must never touch the dev database.
settings.database_url = _test_db(settings.database_url)
settings.migration_database_url = _test_db(settings.migration_database_url)
# Same for Redis: a separate db, emptied per run, so rate-limit counters don't carry over.
settings.redis_url = str(make_url(settings.redis_url).set(database="15"))


@pytest.fixture(scope="session", autouse=True)
def migrated_db() -> Iterator[None]:
    Redis.from_url(settings.redis_url).flushdb()
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.downgrade(cfg, "base")  # also proves every downgrade runs
    command.upgrade(cfg, "head")
    yield
