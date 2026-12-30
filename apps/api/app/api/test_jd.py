"""Reading a job description into job-form suggestions (SOURCING_AI_SPEC §3). Synthetic text
only; the AI is a fake."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.test_auth import browser, make_workspace
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import MUMBAI, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.core.config import settings
from app.modules.llm import service as llm
from app.modules.llm.schemas import JdParse

JD = {"title": "Data Engineer",
      "description": "Build batch pipelines in Mumbai. You know SQL well. Experience: 3-6 years."
                     " Young and energetic team players preferred."}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def fake_ai(monkeypatch: pytest.MonkeyPatch, answer: dict[str, Any]) -> list[str]:
    sent: list[str] = []

    def call(t: llm.Task, c: llm.Choice, user_text: str) -> tuple[str, dict[str, int], float]:
        assert t.name == "jd.parse"
        sent.append(user_text)
        return json.dumps(answer), {"input": 900, "output": 300, "cached": 0}, 0.0

    monkeypatch.setattr(llm, "_call", call)
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-platform-test")
    return sent


def test_free_pass_without_ai(client: TestClient) -> None:
    setup(client)
    r = client.post("/jobs/parse-description", json=JD)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["ai_used"] is False
    assert [k["label"] for k in got["nice_to_have"]] == ["SQL"] and got["must_have"] == []
    assert (got["experience_min"], got["experience_max"]) == (3, 6)
    assert [f["attribute"] for f in got["fairness_flags"]] == ["age"]  # shown, never a filter


def test_ai_pass(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    setup(client)
    sent = fake_ai(monkeypatch, {
        "title": "Data Engineer", "experience_min": 3, "experience_max": 6,
        "must_have": ["sql", "Underwater Basket Weaving"], "nice_to_have": ["SQL"],
        "locations": ["Mumbai", "Atlantis"], "work_mode": "hybrid",
        "education": ["B.Tech"], "certifications": [],
        "fairness_flags": [{"text": "Young and energetic", "attribute": "age"},
                           {"text": "men only", "attribute": "gender"}]})  # not in the text
    got = client.post("/jobs/parse-description", json=JD).json()
    assert got["ai_used"] and got["title"] == "Data Engineer" and got["work_mode"] == "hybrid"
    assert [k["label"] for k in got["must_have"]] == ["SQL"]
    assert got["nice_to_have"] == []  # a skill is in one list only
    assert [p["id"] for p in got["locations"]] == [MUMBAI]
    assert got["unmatched"] == ["Underwater Basket Weaving", "Atlantis"]
    assert {f["text"] for f in got["fairness_flags"]} == {"Young", "Young and energetic"}
    assert sent[0].startswith("<jd>\nTitle: Data Engineer") and sent[0].endswith("</jd>")

    client.post("/jobs/parse-description", json=JD)
    assert len(sent) == 1  # the same text again comes from the cache


def test_needs_jobs_edit(client: TestClient) -> None:
    sign_in(client, make_workspace(permissions=("candidates.view",))["user"])
    assert client.post("/jobs/parse-description", json=JD).status_code == 403


def test_wire_schema_keeps_title_field() -> None:
    wire = llm._wire_schema(JdParse)
    assert "title" in wire["properties"] and "title" in wire["required"]
    assert "title" not in wire  # the cosmetic model title is still dropped
