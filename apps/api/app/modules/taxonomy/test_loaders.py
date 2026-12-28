"""ESCO and O*NET loaders on tiny synthetic files shaped like the official CSVs."""

import csv
from pathlib import Path

from sqlalchemy import create_engine, text

from app.core.config import settings
from app.modules.taxonomy import load_esco, load_onet

U = "http://data.europa.eu/esco/skill/test-"


def _csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _esco(folder: Path) -> None:
    skill = {"conceptType": "KnowledgeSkillCompetence", "status": "released", "hiddenLabels": ""}
    _csv(folder / "skills_en.csv", [
        {**skill, "conceptUri": U + "py", "preferredLabel": "Python (computer programming)",
         "altLabels": "Python\npython programming", "skillType": "knowledge"},
        {**skill, "conceptUri": U + "prog", "preferredLabel": "computer programming",
         "altLabels": "", "skillType": "knowledge"},
        {**skill, "conceptUri": U + "fr", "preferredLabel": "French", "altLabels": "",
         "skillType": "knowledge"},
        {**skill, "conceptUri": U + "old", "preferredLabel": "obsolete skill", "altLabels": "",
         "skillType": "skill/competence", "status": "deprecated"},
    ])
    _csv(folder / "skills_fr.csv", [
        {**skill, "conceptUri": U + "py", "preferredLabel": "Python (programmation informatique)",
         "altLabels": "", "skillType": "knowledge"},
    ])
    _csv(folder / "occupations_en.csv", [
        {"conceptUri": U + "occ", "preferredLabel": "software developer",
         "altLabels": "programmer\nsoftware engineer", "hiddenLabels": "", "status": "released"},
    ])
    _csv(folder / "broaderRelationsSkillPillar_en.csv", [
        {"conceptType": "", "conceptUri": U + "py", "broaderType": "", "broaderUri": U + "prog"},
        {"conceptType": "", "conceptUri": U + "prog", "broaderType": "SkillGroup",
         "broaderUri": "http://data.europa.eu/esco/isced-f/06"},  # a group: dropped
    ])
    _csv(folder / "skillSkillRelations_en.csv", [
        {"originalSkillUri": U + "py", "relationType": "optional", "relatedSkillUri": U + "fr"},
    ])
    _csv(folder / "languageSkillsCollection_en.csv", [{"conceptUri": U + "fr"}])


def test_esco_parse_and_reload(tmp_path: Path) -> None:
    _esco(tmp_path)
    skills, occupations, relations = load_esco.parse(tmp_path)
    by_uri = {s.key: s for s in skills}
    assert set(by_uri) == {U + "py", U + "prog", U + "fr"}  # deprecated one skipped
    assert by_uri[U + "fr"].kind == "language" and by_uri[U + "py"].kind == "knowledge"
    assert ("fr", "Python (programmation informatique)", True) in by_uri[U + "py"].labels
    assert ("en", "python programming", False) in by_uri[U + "py"].labels
    assert {r[2] for r in relations} == {"broader", "related"} and len(relations) == 2
    assert ("en", "software engineer", False) in occupations[0].labels

    engine = create_engine(settings.migration_database_url)
    for _ in range(2):  # loading twice keeps ids and doesn't duplicate labels
        with engine.begin() as c:
            load_esco.write(c, skills, occupations, relations, "test")
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM taxonomy.skills WHERE esco_uri LIKE :u"),
                         {"u": U + "%"}).scalar_one() == 3
        assert c.execute(text(
            "SELECT count(*) FROM taxonomy.skill_labels l JOIN taxonomy.skills s"
            " ON s.id = l.skill_id WHERE s.esco_uri = :u"), {"u": U + "py"}).scalar_one() == 4


def test_onet_parse() -> None:
    occ = [{"O*NET-SOC Code": "15-1252.00", "Title": "Software Developers", "Description": "x"}]
    jobs = [{"O*NET-SOC Code": "15-1252.00", "Title": "Software Developers",
             "Job Title": "Java Developer", "Short Title": "", "Source(s)": "08"},
            {"O*NET-SOC Code": "99-9999.00", "Title": "?", "Job Title": "Orphan",
             "Short Title": "", "Source(s)": "08"}]
    [title] = load_onet.parse(occ, jobs)
    assert title.labels == {("en", "Software Developers", True), ("en", "Java Developer", False)}


def test_onet_tools_skip_names_esco_has() -> None:
    rows = [{"Workplace Example": n} for n in ("Kubernetes", "Python", " Kubernetes ", "")]
    assert [t.key for t in load_onet.tools(rows, known={"python"})] == ["Kubernetes"]
