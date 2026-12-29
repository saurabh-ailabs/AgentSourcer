"""Talent bank: search, tags, bulk add to a job, export, sentence filter. Synthetic data only."""

import csv
import io
import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser
from app.api.test_candidates import ALL, ASHA, add, job
from app.api.test_jobs import setup, skill_id
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import MUMBAI, add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import create, set_role
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.llm import service as llm

EVERYTHING = (*ALL, "data.export")
RAVI = {"full_name": "Ravi Kumar", "email": "ravi.kumar.test@example.com",
        "current_title": "QA Engineer", "current_company": "Globex", "experience_years": 1}
MEENA = {"full_name": "=Meena Shah", "current_title": "Data Analyst",
         "current_company": "Initech", "location_id": MUMBAI, "experience_years": 8}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def people(client: TestClient, ws: dict[str, Any]) -> tuple[str, dict[str, str]]:
    """A job with Asha, Ravi and Meena in it; Asha has the SQL skill. Returns job and ids."""
    j = job(client, ws)
    ids = {str(p["full_name"]): add(client, j, candidate=p).json()["candidate_id"]
           for p in (ASHA, RAVI, MEENA)}
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("INSERT INTO bank.profile_skills (tenant_id, profile_id, skill_id,"
                       " raw_label, source) SELECT c.tenant_id, c.profile_id, :k, 'SQL',"
                       " 'recruiter' FROM bank.candidates c WHERE c.id = :c"),
                  {"k": skill_id(), "c": ids["Asha Rao"]})
    return j, ids


def names(client: TestClient, **f: Any) -> list[str]:
    r = client.post("/bank/search", json={"filter": f})
    assert r.status_code == 200, r.text
    page = r.json()
    assert page["total"] == len(page["rows"])
    return sorted(x["full_name"] for x in page["rows"])


def test_search_filters(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    _, ids = people(client, ws)
    assert names(client) == ["=Meena Shah", "Asha Rao", "Ravi Kumar"]
    assert names(client, q="data") == ["=Meena Shah", "Asha Rao"]  # title words
    assert names(client, q="data acme") == ["Asha Rao"]  # every word must match
    assert names(client, q="sql") == ["Asha Rao"]  # a skill label
    assert names(client, q="100%") == []  # wildcards are literal
    sql = skill_id()
    assert names(client, skill_ids=[sql]) == ["Asha Rao"]
    assert names(client, location_ids=[MUMBAI]) == ["=Meena Shah", "Asha Rao"]
    assert names(client, experience_min=2, experience_max=5) == ["Asha Rao"]
    assert names(client, company="glob") == ["Ravi Kumar"]
    assert names(client, origins=["manual"]) == ["=Meena Shah", "Asha Rao", "Ravi Kumar"]
    assert names(client, origins=["excel"]) == []
    assert names(client, owner_id=str(ws["user"])) == ["=Meena Shah", "Asha Rao", "Ravi Kumar"]
    assert names(client, added_from="2000-01-01", added_to="2000-01-02") == []
    page = client.post("/bank/search", json={"filter": {}, "offset": 2}).json()
    assert page["total"] == 3 and len(page["rows"]) == 1
    assert client.post("/bank/search", json={"filter": {"experience_min": -1}}).status_code == 422


def test_tags_and_undo(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    _, ids = people(client, ws)
    r = client.post("/bank/tags", json={"ids": [ids["Asha Rao"], ids["Ravi Kumar"]],
                                        "add": ["Shortlist ", "Bengaluru drive"]})
    assert r.status_code == 200, r.text
    change = r.json()
    assert len(change["added"]) == 4 and change["removed"] == []
    tags = {t["name"]: t for t in client.get("/bank/options").json()["tags"]}
    assert set(tags) == {"Shortlist", "Bengaluru drive"} and tags["Shortlist"]["count"] == 2
    assert names(client, tag_ids=[tags["Shortlist"]["id"]]) == ["Asha Rao", "Ravi Kumar"]
    again = client.post("/bank/tags", json={"ids": [ids["Asha Rao"]], "add": ["shortlist"]})
    assert again.json()["added"] == []  # names ignore case; already tagged

    off = client.post("/bank/tags", json={"filter": {"q": "asha"},
                                          "remove": [tags["Shortlist"]["id"]]}).json()
    assert len(off["removed"]) == 1
    assert names(client, tag_ids=[tags["Shortlist"]["id"]]) == ["Ravi Kumar"]
    assert client.post("/bank/tags/undo", json=off).status_code == 204
    assert names(client, tag_ids=[tags["Shortlist"]["id"]]) == ["Asha Rao", "Ravi Kumar"]
    assert client.post("/bank/tags/undo", json=change).status_code == 204
    assert names(client, tag_ids=[tags["Shortlist"]["id"]]) == []

    set_role(ws["tenant"], ws["user"], "tenant", ["candidates.view"])
    assert client.post("/bank/tags", json={"ids": [ids["Asha Rao"]],
                                           "add": ["x"]}).status_code == 403
    assert client.get("/bank/options").json()["can_edit"] is False


def test_bulk_add_to_a_job_and_undo(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    first, ids = people(client, ws)
    template = client.get("/process-templates").json()[0]["stages"]
    full = create(client, {"name": "Full", "visibility": "tenant", "stages": template}).json()
    second = job(client, ws, title="QA Lead", process_id=full["id"])
    add(client, second, existing_id=ids["Ravi Kumar"])
    r = client.post("/bank/add-to-job", json={"filter": {}, "job_id": second})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["added"] == 2 and out["already"] == 1
    listed = client.get(f"/jobs/{second}/candidates").json()
    assert len(listed) == 3 and {e["source"] for e in listed} >= {"bank"}

    moved = next(e for e in listed if e["id"] == out["entry_ids"][0])
    later = full["stages"][1]["id"]
    assert client.patch(f"/pipeline-entries/{moved['id']}",
                        json={"stage_id": later}).status_code == 200
    undo = client.post("/bank/add-to-job/undo", json={"entry_ids": out["entry_ids"]})
    assert undo.json() == {"count": 1}  # the moved one stays
    assert len(client.get(f"/jobs/{second}/candidates").json()) == 2
    assert len(client.get(f"/jobs/{first}/candidates").json()) == 3  # untouched


def rows_of(csv_text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff"))))


def test_export(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    j, ids = people(client, ws)
    with tenant_session(ws["tenant"]) as s:  # Ravi leaves every pipeline: no contacts for him
        s.execute(text("DELETE FROM workspace.stage_moves WHERE pipeline_entry_id IN (SELECT id"
                       " FROM workspace.pipeline_entries WHERE candidate_id = :c)"),
                  {"c": ids["Ravi Kumar"]})
        s.execute(text("DELETE FROM workspace.pipeline_entries WHERE candidate_id = :c"),
                  {"c": ids["Ravi Kumar"]})
    r = client.post("/bank/export", json={"filter": {}})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["cache-control"] == "no-store"
    rows = {x["Name"]: x for x in rows_of(r.text)}
    assert rows["Asha Rao"]["Email"] == "asha.rao@example.com"
    assert rows["Ravi Kumar"]["Email"] == ""
    assert "'=Meena Shah" in rows  # a formula-looking cell is defused
    picked = rows_of(client.post("/bank/export", json={"ids": [ids["Asha Rao"]]}).text)
    assert [x["Name"] for x in picked] == ["Asha Rao"]

    set_role(ws["tenant"], ws["user"], "tenant", [p for p in EVERYTHING if p != "contacts.view"])
    assert "Email" not in rows_of(client.post("/bank/export", json={"filter": {}}).text)[0]
    set_role(ws["tenant"], ws["user"], "tenant", ["candidates.view"])
    assert client.post("/bank/export", json={"filter": {}}).status_code == 403
    with tenant_session(ws["tenant"]) as s:
        assert s.execute(text("SELECT count(*) FROM identity.audit_log"
                              " WHERE action = 'bank.exported'")).scalar() == 3


def test_member_sees_only_their_reach(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    sales = client.post("/business-units", json={"name": "Sales"}).json()["id"]
    add(client, job(client, ws), candidate=ASHA)
    add(client, job(client, ws, bu_id=sales), candidate=RAVI)
    member = add_member(ws["tenant"])
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("UPDATE identity.memberships SET bu_id = :b WHERE user_id = :u"),
                  {"b": ws["bu"], "u": member})
    set_role(ws["tenant"], member, "bu", ["candidates.view", "pipeline.move", "data.export"])
    sign_in(client, member)  # Engineering only
    assert names(client) == ["Asha Rao"]
    assert [x["Name"] for x in rows_of(client.post("/bank/export",
                                                   json={"filter": {}}).text)] == ["Asha Rao"]


@pytest.fixture
def fake_filter(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    sent: list[str] = []

    def call(t: llm.Task, c: llm.Choice, user_text: str) -> tuple[str, dict[str, int], float]:
        sent.append(user_text)
        return json.dumps({"keywords": "engineer", "skills": ["SQL", "Klingon"],
                           "skills_mode": "all", "locations": ["Mumbai"],
                           "experience_min": 3, "experience_max": None, "company": None,
                           "ignored": ["under 30"]}), {"input": 90, "output": 40,
                                                       "cached": 0}, 0.0001

    monkeypatch.setattr(llm, "_call", call)
    return sent


def test_a_sentence_becomes_filters(client: TestClient, fake_filter: list[str],
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    setup(client, EVERYTHING)
    assert client.get("/bank/options").json()["ai"] is False
    sentence = {"text": "SQL engineers in Mumbai, 3+ years, under 30"}
    assert client.post("/bank/parse-filter", json=sentence).status_code == 409
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-platform-test")
    assert client.get("/bank/options").json()["ai"] is True
    r = client.post("/bank/parse-filter", json=sentence)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["filter"]["q"] == "engineer" and out["filter"]["experience_min"] == 3
    assert out["filter"]["skill_ids"] == [skill_id()] and out["filter"]["location_ids"] == [MUMBAI]
    assert out["unmatched"] == ["Klingon"] and out["ignored"] == ["under 30"]
    assert "under 30" in fake_filter[0]  # sent as data; the age never becomes a filter
    assert client.post("/bank/search", json={"filter": out["filter"]}).status_code == 200


def test_other_tenants_bank_is_out_of_reach(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    j, ids = people(client, ws)
    entry = add(client, job(client, ws, title="Other"), existing_id=ids["Asha Rao"]).json()
    setup(client, EVERYTHING)  # another tenant
    assert names(client) == []
    tagged = client.post("/bank/tags", json={"ids": list(ids.values()), "add": ["x"]}).json()
    assert tagged["added"] == []
    assert client.post("/bank/add-to-job", json={"ids": list(ids.values()),
                                                 "job_id": j}).status_code == 404
    assert client.post("/bank/add-to-job/undo",
                       json={"entry_ids": [entry["id"]]}).json() == {"count": 0}
    assert rows_of(client.post("/bank/export", json={"ids": list(ids.values())}).text) == []
    sign_in(client, ws["user"])
    assert len(names(client)) == 3
