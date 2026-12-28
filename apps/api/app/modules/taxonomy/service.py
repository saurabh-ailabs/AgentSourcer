"""Taxonomy: shared reference data (places now; skills and titles later). Read-only for the app."""

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import engine
from app.modules.taxonomy.schemas import Place

_COLUMNS = "geonames_id AS id, name, country_code, timezone"


def search_places(query: str, limit: int = 10) -> list[Place]:
    """Cities with a name (any language or spelling) starting with the query, biggest first."""
    # LIKE wildcards are stripped, so a query is always a plain prefix.
    q = query.strip().lower()
    q = q.replace("\\", "").replace("%", "").replace("_", "").replace("|", "")
    if not q:
        return []
    with Session(engine) as s:
        rows = s.execute(
            text(f"SELECT {_COLUMNS} FROM taxonomy.places"
                 " WHERE search_names LIKE :p"
                 " ORDER BY population DESC LIMIT :n"),
            {"p": "%|" + q + "%", "n": limit},
        )
        return [Place(**r._mapping) for r in rows]


def get_places(ids: list[int]) -> dict[int, Place]:
    if not ids:
        return {}
    with Session(engine) as s:
        rows = s.execute(text(f"SELECT {_COLUMNS} FROM taxonomy.places"
                              " WHERE geonames_id = ANY(:ids)"), {"ids": ids})
        return {r.id: Place(**r._mapping) for r in rows}
