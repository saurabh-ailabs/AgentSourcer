"""Jobs: drafts, required fields once open, salary privacy, data scope, process link.
Synthetic data only."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.api.test_auth import browser, make_workspace
from app.api.test_org import MUMBAI, add_member, places, sign_in  # noqa: F401 (fixture)
from app.api.test_processes import as_body, create, set_role
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.taxonomy.store import Concept, upsert

ADMIN = ("jobs.edit", "processes.edit", "bu.manage", "teams.manage", "salary.view")


@pytest.fixture(scope="module", autouse=True)
def taxonomy() -> None:
    sql = Concept("test:jobs-sql", "SQL", "knowledge")
    sql.add("en", "SQL", True)
    title = Concept("15-9999.01", "Data Engineers")
    title.add("en", "Data Engineers", True)
    title.add("en", "Data Engineer")
    with create_engine(settings.migration_database_url).begin() as c:
        upsert(c, "skills", "esco_uri", [sql])
        upsert(c, "titles", "onet_code", [title])


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def setup(client: TestClient, permissions: tuple[str, ...] = ADMIN) -> dict[str, Any]:
    ws = make_workspace(permissions=permissions)
    sign_in(client, ws["user"])
    bu = client.post("/business-units", json={"name": "Engineering"}).json()
    process = create(client, {"name": "Tech", "visibility": "tenant"}).json()
    return {**ws, "bu": UUID(bu["id"]), "process": process}


def draft(ws: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"title": "Data Engineer", "bu_id": str(ws["bu"]),
            "process_id": ws["process"]["id"], **extra}


def skill_id() -> str:
    with create_engine(settings.migration_database_url).connect() as c:
        return str(c.execute(text("SELECT id FROM taxonomy.skills WHERE esco_uri ="
                                  " 'test:jobs-sql'")).scalar_one())


OPEN = {"status": "open", "description": "Build pipelines.", "exp_min": 2, "exp_max": 5,
        "work_mode": "hybrid", "location_ids": [MUMBAI]}


def test_draft_then_open(client: TestClient) -> None:
    ws = setup(client)
    job = client.post("/jobs", json=draft(ws)).json()
    assert job["status"] == "draft" and job["owner_id"] == str(ws["user"])
    assert job["title_id"] is not None  # "Data Engineer" matched the title list by name
    # Past draft, sourcing needs a description, experience, a place and a work mode.
    assert client.put(f"/jobs/{job['id']}", json=draft(ws, status="open")).status_code == 422
    manager = add_member(ws["tenant"])
    opened = client.put(f"/jobs/{job['id']}", json=draft(
        ws, **OPEN, must_skill_ids=[skill_id()], hiring_manager_ids=[str(manager)],
        education=["BSc Computer Science"])).json()
    assert opened["status"] == "open" and opened["locations"][0]["name"] == "Mumbai"
    assert opened["must_skills"][0]["label"] == "SQL" and opened["education"] == [
        "BSc Computer Science"]
    assert opened["hiring_manager_ids"] == [str(manager)]
    closed = client.put(f"/jobs/{job['id']}", json=draft(ws, **{**OPEN, "status": "closed_filled"}))
    assert closed.json()["closed_at"] is not None
    history = client.get(f"/jobs/{job['id']}/history").json()
    assert [h["action"] for h in history] == ["updated", "updated", "created"]
    assert {"status", "description", "skills", "hiring_managers"} <= set(history[1]["fields"])
    assert history[0]["status"] == "closed_filled"
    # The process now shows it is in use, and lists the job.
    process = client.get(f"/processes/{ws['process']['id']}").json()
    assert process["status"] == "in_use" and process["job_count"] == 1
    listed = client.get("/jobs", params={"process_id": ws["process"]["id"]}).json()
    assert [j["id"] for j in listed] == [job["id"]]


def test_bad_references(client: TestClient) -> None:
    ws = setup(client)
    assert client.post("/jobs", json=draft(ws, location_ids=[1])).status_code == 404
    assert client.post("/jobs", json=draft(ws, owner_id=str(make_workspace()["user"]))
                       ).status_code == 404  # not a member of this workspace
    both = draft(ws, must_skill_ids=[skill_id()], nice_skill_ids=[skill_id()])
    assert client.post("/jobs", json=both).status_code == 422
    assert client.post("/jobs", json=draft(ws, salary_min=10)).status_code == 422  # no currency


def test_salary_needs_permission(client: TestClient) -> None:
    ws = setup(client)
    job = client.post("/jobs", json=draft(ws, salary_min=100000, salary_max=150000,
                                          salary_currency="INR")).json()
    assert job["salary_max"] == 150000
    set_role(ws["tenant"], ws["user"], "tenant",
             [p for p in ADMIN if p != "salary.view"])
    hidden = client.get(f"/jobs/{job['id']}").json()
    assert not hidden["salary_visible"] and hidden["salary_min"] is None
    client.put(f"/jobs/{job['id']}", json=draft(ws, title="Senior Data Engineer"))
    with tenant_session(ws["tenant"]) as s:
        kept = s.execute(text("SELECT salary_min, salary_currency FROM workspace.jobs"
                              " WHERE id = :id"), {"id": job["id"]}).one()
    assert (float(kept[0]), kept[1]) == (100000, "INR")  # saving without the right keeps it


def test_process_version_and_archive(client: TestClient) -> None:
    ws = setup(client)
    job = client.post("/jobs", json=draft(ws)).json()
    body = as_body(ws["process"])
    body["stages"].append({**body["stages"][0], "name": "Screen", "type": "screening"})
    client.put(f"/processes/{ws['process']['id']}", json=body)
    pinned = client.get(f"/jobs/{job['id']}").json()["process"]
    assert (pinned["version"], pinned["latest_version"]) == (1, 2)  # jobs keep their version
    assert [st["name"] for st in pinned["stages"]] == ["New"]  # version 1's stages
    client.delete(f"/processes/{ws['process']['id']}")
    r = client.post("/jobs", json=draft(ws))
    assert r.status_code == 409 and r.json()["detail"] == "process_archived"
    # A job already on it carries on.
    assert client.put(f"/jobs/{job['id']}", json=draft(ws, openings=3)).status_code == 200


def test_assigned_scope_sees_own_and_managed_jobs(client: TestClient) -> None:
    ws = setup(client)
    member = add_member(ws["tenant"])
    managed = client.post("/jobs", json=draft(ws, hiring_manager_ids=[str(member)])).json()
    other = client.post("/jobs", json=draft(ws, title="Analyst")).json()
    set_role(ws["tenant"], member, "own_assigned", ["jobs.edit"])
    sign_in(client, member)
    assert [j["id"] for j in client.get("/jobs").json()] == [managed["id"]]
    assert client.get(f"/jobs/{other['id']}").status_code == 404
    # Editing their job is fine; moving it to a unit out of reach isn't.
    assert client.put(f"/jobs/{managed['id']}", json=draft(ws, openings=2)).status_code == 200
    set_role(ws["tenant"], member, "own_assigned", [])
    assert client.put(f"/jobs/{managed['id']}", json=draft(ws)).status_code == 403
    assert client.post("/jobs", json=draft(ws)).status_code == 403


def test_bu_scope(client: TestClient) -> None:
    ws = setup(client)
    sales = client.post("/business-units", json={"name": "Sales"}).json()["id"]
    in_eng = client.post("/jobs", json=draft(ws)).json()
    client.post("/jobs", json=draft(ws, bu_id=sales))
    member = add_member(ws["tenant"])
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("UPDATE identity.memberships SET bu_id = :b WHERE user_id = :u"),
                  {"b": ws["bu"], "u": member})
    set_role(ws["tenant"], member, "bu", ["jobs.edit"])
    sign_in(client, member)
    assert [j["id"] for j in client.get("/jobs").json()] == [in_eng["id"]]
    assert client.post("/jobs", json=draft(ws, bu_id=sales)).status_code == 403
    assert client.post("/jobs", json=draft(ws)).status_code == 201


def test_cross_tenant(client: TestClient) -> None:
    a = setup(client)
    job = client.post("/jobs", json=draft(a)).json()
    b = setup(client)
    assert client.get("/jobs").json() == []
    assert client.get(f"/jobs/{job['id']}").status_code == 404
    assert client.get(f"/jobs/{job['id']}/history").status_code == 404
    assert client.put(f"/jobs/{job['id']}", json=draft(b)).status_code == 404
    # Nor can B's job use A's process or business unit.
    assert client.post("/jobs", json=draft(b, process_id=a["process"]["id"])).status_code == 404
    assert client.post("/jobs", json=draft(b, bu_id=str(a["bu"]))).status_code == 404
