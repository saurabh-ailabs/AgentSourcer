"""Load job titles and software tools from the O*NET 31.1 Database.

O*NET is free under CC BY 4.0 from the official download page (no scraping); the UI credits
USDOL/ETA. Each occupation keeps its own title plus its job titles and short titles as labels.
Software tools (Kubernetes, React, Tableau...) fill ESCO's gap in named technology: each becomes a
skill of kind 'tool', unless an ESCO skill already has that name. Load ESCO first.
Run: uv run python -m app.modules.taxonomy.load_onet
"""

import csv
import io
import urllib.request

from sqlalchemy import create_engine, text

from app.core.config import settings
from app.modules.taxonomy.store import Concept, record_version, upsert

VERSION = "31.1"
BASE = "https://www.onetcenter.org/dl_files/database/db_31_1_csv/"


def _read(name: str) -> list[dict[str, str]]:
    with urllib.request.urlopen(BASE + name, timeout=120) as r:  # noqa: S310 (fixed https URL)
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))


def parse(occupations: list[dict[str, str]], job_titles: list[dict[str, str]]) -> list[Concept]:
    """Rows from occupation_data.csv and job_titles.csv → one title concept per occupation."""
    titles = {r["O*NET-SOC Code"]: Concept(r["O*NET-SOC Code"], r["Title"]) for r in occupations}
    for t in titles.values():
        t.add("en", t.preferred_label, preferred=True)
    for r in job_titles:
        if title := titles.get(r["O*NET-SOC Code"]):
            title.add("en", r["Job Title"])
            title.add("en", r.get("Short Title") or "")
    return list(titles.values())


def tools(software: list[dict[str, str]], known: set[str]) -> list[Concept]:
    """Distinct tools from software_skills.csv, minus those named like a known skill."""
    found: dict[str, Concept] = {}
    for r in software:
        name = " ".join(r["Workplace Example"].split())
        if name and name.lower() not in known and name not in found:
            found[name] = Concept(name, name, "tool")
            found[name].add("en", name, preferred=True)
    return list(found.values())


def main() -> None:
    titles = parse(_read("occupation_data.csv"), _read("job_titles.csv"))
    software = _read("software_skills.csv")
    # The app role can only read taxonomy; the loader writes as the owner.
    with create_engine(settings.migration_database_url).begin() as c:
        upsert(c, "titles", "onet_code", titles)
        # ESCO names often carry a note: "Python (computer programming)" is the tool "Python".
        known = set(c.execute(text(
            "SELECT lower(regexp_replace(preferred_label, '\\s*\\(.*\\)$', ''))"
            " FROM taxonomy.skills WHERE esco_uri IS NOT NULL")).scalars())
        found = tools(software, known)
        upsert(c, "skills", "onet_tool", found)
        record_version(c, "onet", VERSION)
    print(f"Loaded {len(titles)} O*NET occupations, {sum(len(t.labels) for t in titles)} titles,"
          f" {len(found)} software tools.")


if __name__ == "__main__":
    main()
