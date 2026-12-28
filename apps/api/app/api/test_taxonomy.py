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


def test_title_search(client: TestClient) -> None:
    sign_in(client, make_workspace()["user"])
    titles = client.get("/titles", params={"q": "java dev"}).json()
    assert [(t["label"], t["matched"]) for t in titles] == [("Software Developers",
                                                            "Java Developer")]
