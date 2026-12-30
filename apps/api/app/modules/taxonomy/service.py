"""Taxonomy: shared reference data (places, skills, job titles). Read-only for the app."""

import re
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import engine
from app.modules.taxonomy.schemas import Coords, Place, Skill, SkillTerms, Title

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


def _plain(query: str) -> str:
    # LIKE wildcards are stripped, so a query is always plain text.
    return " ".join(query.lower().replace("\\", "").replace("%", "").replace("_", "").split())


def _search(kind: Literal["skill", "title"], query: str, limit: int) -> list[dict[str, object]]:
    """Concepts with a name in any language matching the query: exact, then the query as a whole
    word ("Microsoft Excel" for "excel"), then starts-with, then a word that starts with it, then
    contains (3+ characters); shorter names first."""
    q = _plain(query)
    if not q:
        return []
    table, labels, owner = {"skill": ("skills", "skill_labels", "skill_id"),
                            "title": ("titles", "title_labels", "title_id")}[kind]
    extra = ", c.kind" if kind == "skill" else ""
    # Under 3 characters the trigram index can't help, so only names starting with it.
    pattern = f"%{q}%" if len(q) >= 3 else f"{q}%"
    with Session(engine) as s:
        rows = s.execute(text(  # noqa: S608 (table names are literals)
            f"WITH m AS (SELECT DISTINCT ON (l.{owner}) l.{owner} AS id, l.label, l.is_preferred,"
            "  CASE WHEN lower(l.label) = :q THEN 0 WHEN lower(l.label) ~ :whole THEN 1"
            "   WHEN lower(l.label) LIKE :prefix THEN 2 WHEN lower(l.label) LIKE :word THEN 3"
            "   ELSE 4 END AS rank"
            f" FROM taxonomy.{labels} l WHERE lower(l.label) LIKE :pattern"
            # Ties go to the concept's own name, then the shorter name.
            f" ORDER BY l.{owner}, rank, l.is_preferred DESC, length(l.label), l.label)"
            f" SELECT c.id, c.preferred_label AS label{extra}, m.label AS matched"
            f" FROM m JOIN taxonomy.{table} c ON c.id = m.id"
            # Across concepts too: a concept's own name beats another concept's synonym.
            " ORDER BY m.rank, m.is_preferred DESC, length(m.label), c.preferred_label LIMIT :n"),
            {"q": q, "whole": rf"\m{re.escape(q)}\M", "prefix": f"{q}%", "word": f"% {q}%",
             "pattern": pattern, "n": limit})
        return [{**r._mapping, "matched": None if r.matched.lower() == r.label.lower()
                 else r.matched} for r in rows]


def search_skills(query: str, limit: int = 10) -> list[Skill]:
    return [Skill.model_validate(r) for r in _search("skill", query, limit)]


def search_titles(query: str, limit: int = 10) -> list[Title]:
    return [Title.model_validate(r) for r in _search("title", query, limit)]


def title_by_label(label: str) -> UUID | None:
    """The title whose name (any language) is exactly this, preferring its own name."""
    with Session(engine) as s:
        found: UUID | None = s.execute(text(
            "SELECT title_id FROM taxonomy.title_labels WHERE lower(label) = :q"
            " ORDER BY is_preferred DESC LIMIT 1"), {"q": " ".join(label.lower().split())}
        ).scalar()
        return found


def skills_by_labels(labels: list[str]) -> dict[str, UUID]:
    """Exact (case-insensitive) matches of labels in any language: {lowercased label: skill}.
    Labels with no exact match are left out."""
    keys = list({" ".join(x.lower().split()) for x in labels if x.strip()})
    if not keys:
        return {}
    with Session(engine) as s:
        rows = s.execute(text(
            "SELECT DISTINCT ON (lower(label)) lower(label) AS k, skill_id"
            " FROM taxonomy.skill_labels WHERE lower(label) = ANY(:ks)"
            " ORDER BY lower(label), is_preferred DESC"), {"ks": keys}).all()
        return {r.k: r.skill_id for r in rows}


def get_skills(ids: list[UUID]) -> dict[UUID, Skill]:
    if not ids:
        return {}
    with Session(engine) as s:
        rows = s.execute(text("SELECT id, preferred_label AS label, kind FROM taxonomy.skills"
                              " WHERE id = ANY(:ids)"), {"ids": ids})
        return {r.id: Skill.model_validate(r._mapping) for r in rows}


def skill_terms(ids: list[UUID]) -> dict[UUID, SkillTerms]:
    """Each skill's labels and its neighbours: what counts as a match (labels) or a related
    skill (0.6 in the pre-score, AI spec §7.1.2)."""
    if not ids:
        return {}
    with Session(engine) as s:
        labels = s.execute(text("SELECT skill_id, label FROM taxonomy.skill_labels"
                                " WHERE skill_id = ANY(:ids)"), {"ids": ids}).all()
        near = s.execute(text(
            "SELECT parent_id AS a, child_id AS b FROM taxonomy.skill_relations"
            " WHERE parent_id = ANY(:ids) UNION"
            " SELECT child_id, parent_id FROM taxonomy.skill_relations WHERE child_id = ANY(:ids)"),
            {"ids": ids}).all()
    out = {i: SkillTerms(labels=[], related=[]) for i in ids}
    for r in labels:
        out[r.skill_id].labels.append(r.label)
    for r in near:
        if r.a in out and r.b not in out[r.a].related:
            out[r.a].related.append(r.b)
    return out


def title_labels(title_id: UUID) -> list[str]:
    """A title's names (other names count as the same title, AI spec §3.3)."""
    with Session(engine) as s:
        return list(s.execute(text("SELECT DISTINCT label FROM taxonomy.title_labels"
                                   " WHERE title_id = :t"), {"t": title_id}).scalars())


def place_coords(ids: list[int]) -> dict[int, Coords]:
    if not ids:
        return {}
    with Session(engine) as s:
        rows = s.execute(text("SELECT geonames_id AS id, lat, lon, country_code"
                              " FROM taxonomy.places WHERE geonames_id = ANY(:ids)"), {"ids": ids})
        return {r.id: Coords(lat=r.lat, lon=r.lon, country_code=r.country_code) for r in rows}
