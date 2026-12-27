from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

from app.core.config import settings


def _test_db(url: str) -> str:
    return make_url(url).set(database="app_test").render_as_string(hide_password=False)


# Point every engine at app_test before app.core.db is imported: the session fixture below
# drops and rebuilds the schema, so it must never touch the dev database.
settings.database_url = _test_db(settings.database_url)
settings.migration_database_url = _test_db(settings.migration_database_url)


@pytest.fixture(scope="session", autouse=True)
def migrated_db() -> Iterator[None]:
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.downgrade(cfg, "base")  # also proves every downgrade runs
    command.upgrade(cfg, "head")
    yield
