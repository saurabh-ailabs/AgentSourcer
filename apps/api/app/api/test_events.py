"""Events: details, jobs inside them, data scope, history. Synthetic data only."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser
from app.api.test_jobs import ADMIN, draft, setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import MUMBAI, add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.core.tenant import tenant_session

ALL = (*ADMIN, "events.edit")


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def event(ws: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"name": "Campus 2027", "type": "campus", "bu_ids": [str(ws["bu"])], **extra}


def test_event_with_jobs_and_history(client: TestClient) -> None:
    ws = setup(client, ALL)
    e = client.post("/events", json=event(ws, location_ids=[MUMBAI], start_date="2027-01-10",
                                          end_date="2027-01-12",
                                          default_process_id=ws["process"]["id"])).json()
    assert e["status"] == "planned" and e["locations"][0]["name"] == "Mumbai"
    assert e["owner_id"] == str(ws["user"]) and e["job_count"] == 0
    job = client.post("/jobs", json=draft(ws)).json()
    assert client.post(f"/events/{e['id']}/jobs", json={"job_id": job["id"]}).status_code == 204
    assert client.post(f"/events/{e['id']}/jobs", json={"job_id": job["id"]}).status_code == 204
    assert client.get(f"/events/{e['id']}").json()["job_count"] == 1  # added once
    assert [x["name"] for x in client.get(f"/jobs/{job['id']}").json()["events"]] == [
        "Campus 2027"]
    listed = client.get("/jobs", params={"event_id": e["id"]}).json()
    assert [j["id"] for j in listed] == [job["id"]]
    saved = client.put(f"/events/{e['id']}", json=event(ws, status="active", name="Campus Q1"))
    assert saved.json()["status"] == "active"
    client.delete(f"/events/{e['id']}/jobs/{job['id']}")
    assert client.get("/jobs", params={"event_id": e["id"]}).json() == []
    history = client.get(f"/events/{e['id']}/history").json()
    assert [h["action"] for h in history] == ["job_removed", "updated", "job_added", "created"]
    assert history[0]["job_title"] == "Data Engineer"
    assert {"name", "status", "dates", "locations", "process"} <= set(history[1]["fields"])


def test_rules(client: TestClient) -> None:
    ws = setup(client, ALL)
    late = event(ws, start_date="2027-02-01", end_date="2027-01-01")
    assert client.post("/events", json=late).status_code == 422
    client.delete(f"/processes/{ws['process']['id']}")
    r = client.post("/events", json=event(ws, default_process_id=ws["process"]["id"]))
    assert r.status_code == 409 and r.json()["detail"] == "process_archived"
    set_role(ws["tenant"], ws["user"], "tenant", list(ADMIN))  # no events.edit
    assert client.post("/events", json=event(ws)).status_code == 403


def test_scope(client: TestClient) -> None:
    ws = setup(client, ALL)
    sales = client.post("/business-units", json={"name": "Sales"}).json()["id"]
    team = client.post("/teams", json={"name": "Campus team"}).json()["id"]
    in_eng = client.post("/events", json=event(ws)).json()
    in_sales = client.post("/events", json=event(ws, bu_ids=[sales], name="Sales drive")).json()
    teamed = client.post("/events", json=event(ws, bu_ids=[], team_id=team, name="Team")).json()
    hidden_job = client.post("/jobs", json=draft(ws, bu_id=sales)).json()
    team_job = client.post("/jobs", json=draft(ws, bu_id=sales, team_id=team)).json()
    member = add_member(ws["tenant"])
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("UPDATE identity.memberships SET bu_id = :b WHERE user_id = :u"),
                  {"b": ws["bu"], "u": member})
    set_role(ws["tenant"], member, "bu", ["events.edit", "jobs.edit"])
    sign_in(client, member)
    assert {e["id"] for e in client.get("/events").json()} == {in_eng["id"]}
    assert client.get(f"/events/{in_sales['id']}").status_code == 404
    # A job they can't see can't be put in their event.
    r = client.post(f"/events/{in_eng['id']}/jobs", json={"job_id": hidden_job["id"]})
    assert r.status_code == 404
    # In a team: its events and jobs show, whatever the role's scope (PRD §3.3).
    client.post("/auth/logout")
    sign_in(client, ws["user"])
    client.put(f"/teams/{team}", json={"name": "Campus team", "member_ids": [str(member)]})
    set_role(ws["tenant"], member, "own_assigned", [])
    sign_in(client, member)
    assert {e["id"] for e in client.get("/events").json()} == {teamed["id"]}
    assert [j["id"] for j in client.get("/jobs").json()] == [team_job["id"]]
    assert client.put(f"/events/{teamed['id']}", json=event(ws, bu_ids=[], team_id=team)
                      ).status_code == 403  # sees it, but no events.edit


def test_cross_tenant(client: TestClient) -> None:
    a = setup(client, ALL)
    e = client.post("/events", json=event(a)).json()
    job = client.post("/jobs", json=draft(a)).json()
    b = setup(client, ALL)
    mine = client.post("/events", json=event(b)).json()
    assert [x["id"] for x in client.get("/events").json()] == [mine["id"]]
    assert client.get(f"/events/{e['id']}").status_code == 404
    assert client.get(f"/events/{e['id']}/history").status_code == 404
    assert client.put(f"/events/{e['id']}", json=event(b)).status_code == 404
    assert client.post(f"/events/{e['id']}/jobs", json={"job_id": job["id"]}).status_code == 404
    assert client.post(f"/events/{mine['id']}/jobs", json={"job_id": job["id"]}
                       ).status_code == 404  # A's job into B's event
    assert client.post("/events", json=event(b, bu_ids=[str(a["bu"])])).status_code == 404
    assert client.post("/events", json=event(b, default_process_id=a["process"]["id"])
                       ).status_code == 404
