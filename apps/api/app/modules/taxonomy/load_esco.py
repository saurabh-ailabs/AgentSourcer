"""Load skills and occupations from ESCO CSV packages into taxonomy.skills and taxonomy.titles.

ESCO is the European Commission's free multilingual classification. Its download page emails a
link, so a person downloads the CSV packages (English plus ar, fr, de, es) and unzips them into
one folder; this loader only reads that folder. Hindi isn't in ESCO: Hindi resumes match through
the English labels and the cached synonym step (SOURCING_AI_SPEC §4.1).
Run: uv run python -m app.modules.taxonomy.load_esco <folder> [--version 1.2.1]
"""

import argparse
import csv
import re
import sys
from pathlib import Path

from sqlalchemy import Connection, create_engine, text

from app.core.config import settings
from app.modules.taxonomy.store import Concept, record_version, upsert

LANGS = ("en", "ar", "fr", "de", "es")
REQUIRED = {
    "skills": {"conceptUri", "preferredLabel", "altLabels", "skillType"},
    "occupations": {"conceptUri", "preferredLabel", "altLabels"},
    "broaderRelationsSkillPillar": {"conceptUri", "broaderUri"},
    "skillSkillRelations": {"originalSkillUri", "relatedSkillUri"},
    "languageSkillsCollection": {"conceptUri"},
}


def _rows(path: Path, kind: str) -> list[dict[str, str]]:
    # Downloaded data: parsed as plain CSV, nothing in it is run.
    csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED[kind] - set(reader.fieldnames or [])
        if missing:
            sys.exit(f"{path.name}: missing columns {sorted(missing)}; found {reader.fieldnames}."
                     " The ESCO CSV format may have changed: update load_esco.REQUIRED.")
        return list(reader)


def _files(folder: Path, kind: str) -> dict[str, Path]:
    """lang → file, e.g. skills_en.csv; relation files exist once per package, so any one does."""
    found = {}
    for p in sorted(folder.rglob(f"{kind}_*.csv")):
        if m := re.fullmatch(rf"{kind}_([a-z]{{2}})\.csv", p.name):
            found[m[1]] = p
    return found


def _labels(row: dict[str, str]) -> list[str]:
    # Alternative and hidden labels hold several names in one cell, one per line.
    return [x for col in ("altLabels", "hiddenLabels") for x in (row.get(col) or "").splitlines()]


def parse(folder: Path) -> tuple[list[Concept], list[Concept], list[tuple[str, str, str]]]:
    """→ skills, occupations, relations (parent URI, child URI, broader|related)."""
    skill_files, occ_files = _files(folder, "skills"), _files(folder, "occupations")
    if "en" not in skill_files or "en" not in occ_files:
        sys.exit(f"No skills_en.csv / occupations_en.csv under {folder}. English is required.")
    languages = set()
    if files := _files(folder, "languageSkillsCollection"):
        languages = {r["conceptUri"] for r in _rows(next(iter(files.values())),
                                                     "languageSkillsCollection")}

    skills: dict[str, Concept] = {}
    for lang in [x for x in LANGS if x in skill_files]:
        for r in _rows(skill_files[lang], "skills"):
            if r.get("status", "released") != "released":
                continue
            uri = r["conceptUri"]
            if lang == "en":
                kind = ("language" if uri in languages
                        else "knowledge" if r["skillType"] == "knowledge" else "skill")
                skills[uri] = Concept(uri, r["preferredLabel"].strip(), kind)
            if s := skills.get(uri):
                s.add(lang, r["preferredLabel"], preferred=True)
                for label in _labels(r):
                    s.add(lang, label)

    occupations: dict[str, Concept] = {}
    for lang in [x for x in LANGS if x in occ_files]:
        for r in _rows(occ_files[lang], "occupations"):
            if r.get("status", "released") != "released":
                continue
            uri = r["conceptUri"]
            if lang == "en":
                occupations[uri] = Concept(uri, r["preferredLabel"].strip())
            if o := occupations.get(uri):
                o.add(lang, r["preferredLabel"], preferred=True)
                for label in _labels(r):
                    o.add(lang, label)

    relations: list[tuple[str, str, str]] = []
    if files := _files(folder, "broaderRelationsSkillPillar"):
        relations += [(r["broaderUri"], r["conceptUri"], "broader")
                      for r in _rows(next(iter(files.values())), "broaderRelationsSkillPillar")]
    if files := _files(folder, "skillSkillRelations"):
        relations += [(r["originalSkillUri"], r["relatedSkillUri"], "related")
                      for r in _rows(next(iter(files.values())), "skillSkillRelations")]
    # Relations to skill groups (not loaded as skills) are dropped.
    relations = [x for x in relations if x[0] in skills and x[1] in skills]
    return list(skills.values()), list(occupations.values()), relations


def write(c: Connection, skills: list[Concept], occupations: list[Concept],
          relations: list[tuple[str, str, str]], version: str) -> None:
    ids = upsert(c, "skills", "esco_uri", skills)
    upsert(c, "titles", "esco_uri", occupations)
    if relations:
        c.execute(text("INSERT INTO taxonomy.skill_relations (parent_id, child_id, kind)"
                       " VALUES (:p, :c, :k) ON CONFLICT DO NOTHING"),
                  [{"p": ids[p], "c": ids[ch], "k": k} for p, ch, k in relations])
    record_version(c, "esco", version)


def main() -> None:
    ap = argparse.ArgumentParser(description="Load ESCO skills and occupations.")
    ap.add_argument("folder", type=Path, help="folder with the unzipped ESCO CSV packages")
    ap.add_argument("--version", default="1.2.1")
    args = ap.parse_args()
    skills, occupations, relations = parse(args.folder)
    # The app role can only read taxonomy; the loader writes as the owner.
    with create_engine(settings.migration_database_url).begin() as c:
        write(c, skills, occupations, relations, args.version)
    langs = sorted({lang for s in skills for lang, _, _ in s.labels})
    print(f"Loaded ESCO {args.version}: {len(skills)} skills, {len(occupations)} occupations,"
          f" {len(relations)} relations; languages {', '.join(langs)}.")


if __name__ == "__main__":
    main()
