"""Writes skills and titles for the loaders. Upserts, never deletes: jobs and profiles keep
pointing at concepts a newer release drops."""

from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from sqlalchemy import Connection, text
from uuid_utils.compat import uuid7


@dataclass
class Concept:
    key: str  # ESCO URI, O*NET-SOC code or O*NET tool name
    preferred_label: str
    kind: str = "skill"  # skills only
    labels: set[tuple[str, str, bool]] = field(default_factory=set)  # (lang, label, preferred)

    def add(self, lang: str, label: str, preferred: bool = False) -> None:
        label = " ".join(label.split())
        if label and len(label) <= 300:
            self.labels.add((lang, label, preferred))


def _chunks(rows: list[dict[str, object]], size: int = 5000) -> list[list[dict[str, object]]]:
    return [rows[i:i + size] for i in range(0, len(rows), size)]


def upsert(c: Connection, table: Literal["skills", "titles"],
           key: Literal["esco_uri", "onet_code", "onet_tool"],
           items: list[Concept]) -> dict[str, UUID]:
    """Upserts concepts and replaces their labels; returns key → id."""
    ids: dict[str, UUID] = {r[0]: r[1] for r in c.execute(text(  # noqa: S608 (literals only)
        f"SELECT {key}, id FROM taxonomy.{table} WHERE {key} IS NOT NULL"))}
    for item in items:
        ids.setdefault(item.key, uuid7())
    rows: list[dict[str, object]] = [
        {"id": ids[i.key], "k": i.key, "p": i.preferred_label, "kind": i.kind} for i in items]
    cols, vals, upd = ("id, " + key + ", preferred_label", ":id, :k, :p",
                       "preferred_label = EXCLUDED.preferred_label")
    if table == "skills":
        cols, vals, upd = cols + ", kind", vals + ", :kind", upd + ", kind = EXCLUDED.kind"
    for chunk in _chunks(rows):
        c.execute(text(f"INSERT INTO taxonomy.{table} ({cols}) VALUES ({vals})"  # noqa: S608
                       f" ON CONFLICT ({key}) DO UPDATE SET {upd}"), chunk)

    owner = "skill_id" if table == "skills" else "title_id"
    labels_table = f"taxonomy.{table[:-1]}_labels"
    langs = sorted({lang for i in items for lang, _, _ in i.labels})
    c.execute(text(f"DELETE FROM {labels_table} WHERE {owner} = ANY(:ids)"  # noqa: S608
                   " AND lang = ANY(:langs)"),
              {"ids": [ids[i.key] for i in items], "langs": langs})
    labels: list[dict[str, object]] = []
    for i in items:
        best: dict[tuple[str, str], bool] = {}
        for lang, label, preferred in i.labels:  # one row per (lang, label); preferred wins
            best[(lang, label)] = best.get((lang, label), False) or preferred
        labels += [{"o": ids[i.key], "lang": lang, "l": label, "p": p}
                   for (lang, label), p in best.items()]
    for chunk in _chunks(labels):
        c.execute(text(f"INSERT INTO {labels_table} ({owner}, lang, label, is_preferred)"  # noqa: S608
                       " VALUES (:o, :lang, :l, :p)"), chunk)
    return ids


def record_version(c: Connection, source: str, version: str) -> None:
    c.execute(text("INSERT INTO taxonomy.taxonomy_versions (source, version) VALUES (:s, :v)"
                   " ON CONFLICT (source, version) DO UPDATE SET loaded_at = now()"),
              {"s": source, "v": version})
