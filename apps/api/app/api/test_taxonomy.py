"""Skill and job title search. Synthetic concepts only."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.api.test_auth import browser, make_workspace
from app.api.test_org import sign_in
from app.core.config import settings
from app.modules.taxonomy.store import Concept, upsert


@pytest.fixture
def client() -> Iterator[TestClient]:
    # Taxonomy is read-only for the app role; tests write it as the owner, like the loaders.
    js = Concept("test:js", "JavaScript")
    for lang, label in (("en", "JavaScript"), ("en", "JS"), ("en", "ECMAScript"),
                        ("fr", "programmation JavaScript")):
        js.add(lang, label, preferred=label == "JavaScript")
    java = Concept("test:java", "Java (computer programming)", "knowledge")
    java.add("en", "Java (computer programming)", True)
    java.add("en", "Java")
    dev = Concept("15-0000.01", "Software Developers")
    dev.add("en", "Software Developers", True)
    dev.add("en", "Java Developer")
    with create_engine(settings.migration_database_url).begin() as c:
        upsert(c, "skills", "esco_uri", [js, java])
        upsert(c, "titles", "onet_code", [dev])
    with browser() as c:
        yield c


def test_skill_search(client: TestClient) -> None:
    assert client.get("/skills", params={"q": "java"}).status_code == 401  # signed in only
    sign_in(client, make_workspace()["user"])

    def search(q: str) -> list[tuple[str, str | None]]:
        return [(s["label"], s["matched"]) for s in client.get("/skills", params={"q": q}).json()]

    # Exact name first, then names starting with it, then names containing it.
    assert search("java") == [("Java (computer programming)", "Java"), ("JavaScript", None)]
    assert search("js") == [("JavaScript", "JS")]  # a synonym, short query
    assert search("script") == [("JavaScript", None)]  # own name beats an equal synonym
    assert search("ecma") == [("JavaScript", "ECMAScript")]
    # French: a name that starts with the query beats one that only contains it.
    assert search("programmation j") == [("JavaScript", "programmation JavaScript")]
    assert search("%_") == []


def test_own_name_beats_another_skills_synonym(client: TestClient) -> None:
    sign_in(client, make_workspace()["user"])
    pm = Concept("test:pm", "project management")
    pm.add("en", "project management", True)
    other = Concept("test:pc", "project commissioning")
    other.add("en", "project commissioning", True)
    other.add("en", "project management")  # ESCO really lists this
    with create_engine(settings.migration_database_url).begin() as c:
        upsert(c, "skills", "esco_uri", [pm, other])
    found = client.get("/skills", params={"q": "project man"}).json()
    assert [s["label"] for s in found[:2]] == ["project management", "project commissioning"]


def test_title_search(client: TestClient) -> None:
    sign_in(client, make_workspace()["user"])
    titles = client.get("/titles", params={"q": "java dev"}).json()
    assert [(t["label"], t["matched"]) for t in titles] == [("Software Developers",
                                                            "Java Developer")]


def test_whole_word_beats_start_of_longer_word(client: TestClient) -> None:
    sign_in(client, make_workspace()["user"])
    tools = [Concept(n, n, "tool") for n in ("ExcelTrans Translator", "Microsoft Excel")]
    for t in tools:
        t.add("en", t.key, True)
    with create_engine(settings.migration_database_url).begin() as c:
        upsert(c, "skills", "onet_tool", tools)
    found = client.get("/skills", params={"q": "excel"}).json()
    assert [s["label"] for s in found] == ["Microsoft Excel", "ExcelTrans Translator"]
