"""Candidates: manual add, duplicates, pipeline moves, contacts, notes, scope and isolation.
Synthetic data only."""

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
from app.api.test_processes import create, set_role
from app.core.tenant import tenant_session

ALL = (*ADMIN, "pipeline.move", "candidates.view", "contacts.view", "feedback.give")
ASHA = {"full_name": "Asha Rao", "email": "Asha.Rao@Example.com", "phone": "+91 98765 43210",
        "current_title": "Data Engineer", "current_company": "Acme", "location_id": MUMBAI,
        "experience_years": 4.5, "links": ["https://www.linkedin.com/in/asha-rao-test/"]}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def job(client: TestClient, ws: dict[str, Any], **extra: Any) -> str:
    return str(client.post("/jobs", json=draft(ws, **extra)).json()["id"])


def add(client: TestClient, job_id: str, **body: Any) -> Any:
    return client.post(f"/jobs/{job_id}/candidates", json=body)


def test_add_by_hand_lands_in_the_first_stage(client: TestClient) -> None:
    ws = setup(client, ALL)
    j = job(client, ws)
    r = add(client, j, candidate=ASHA, note="Met at the meetup.")
    assert r.status_code == 201
    entry = r.json()
    first = ws["process"]["stages"][0]
    assert entry["stage_id"] == first["id"] and entry["source"] == "manual"
    assert entry["status_id"] == next(x["id"] for x in first["statuses"] if x["is_default"])
    assert entry["candidate"]["location"]["name"] == "Mumbai"
    assert entry["candidate"]["total_experience_months"] == 54
    assert [c["id"] for c in client.get(f"/jobs/{j}/candidates").json()] == [entry["id"]]

    detail = client.get(f"/candidates/{entry['candidate_id']}").json()
    assert {(c["kind"], c["value"]) for c in detail["contacts"]} == {
        ("email", "asha.rao@example.com"), ("phone", "+919876543210")}
    assert detail["links"] == [{"kind": "linkedin",
                                "url": "https://www.linkedin.com/in/asha-rao-test/"}]
    assert [n["body"] for n in detail["notes"]] == ["Met at the meetup."]
    assert detail["entries"][0]["job_title"] == "Data Engineer"
    with tenant_session(ws["tenant"]) as s:  # stored encrypted, never as text
        stored = s.execute(text("SELECT value_encrypted FROM bank.contact_points")).scalars()
        assert all(b"example.com" not in bytes(v) for v in stored)


def test_duplicates_are_never_silent(client: TestClient) -> None:
    ws = setup(client, ALL)
    j1, j2 = job(client, ws), job(client, ws, title="Analytics Engineer")
    first = add(client, j1, candidate=ASHA).json()
    same_email = {"full_name": "A. Rao", "email": "asha.rao@example.com"}
    found = client.post("/candidates/duplicates", json=same_email).json()
    assert [(d["candidate_id"], d["reason"]) for d in found] == [(first["candidate_id"], "email")]
    assert add(client, j2, candidate=same_email).json()["detail"] == "duplicate"
    # An exact match can't be kept separate: add the existing candidate instead.
    assert add(client, j2, candidate=same_email, keep_separate=True).status_code == 409
    via_link = {"full_name": "Asha", "links": ["linkedin.com/in/Asha-Rao-Test"]}
    assert client.post("/candidates/duplicates", json=via_link).json()[0]["reason"] == "link"
    again = add(client, j2, existing_id=first["candidate_id"])
    assert again.status_code == 201 and again.json()["source"] == "bank"
    assert add(client, j2, existing_id=first["candidate_id"]).json()["detail"] == "already_in_job"
    # A similar name at the same company may be someone else; the recruiter decides.
    namesake = {"full_name": "Asha Rao", "current_company": "acme"}
    assert add(client, j1, candidate=namesake).json()["detail"] == "duplicate"
    kept = add(client, j1, candidate=namesake, keep_separate=True)
    assert kept.status_code == 201 and kept.json()["candidate_id"] != first["candidate_id"]
    assert client.post("/candidates/duplicates", json={"full_name": "Ravi Kumar"}).json() == []


def test_moves_follow_the_jobs_process(client: TestClient) -> None:
    ws = setup(client, ALL)
    template = client.get("/process-templates").json()[0]["stages"]
    full = create(client, {"name": "Full", "visibility": "tenant", "stages": template}).json()
    entry = add(client, job(client, ws, process_id=full["id"]), candidate=ASHA).json()
    stages = full["stages"]
    hired = next(st for st in stages if st["type"] == "hired")
    moved = client.patch(f"/pipeline-entries/{entry['id']}", json={"stage_id": hired["id"]})
    assert moved.status_code == 200 and moved.json()["outcome"] == "hired"
    back = client.patch(f"/pipeline-entries/{entry['id']}", json={"stage_id": stages[0]["id"]})
    assert back.json()["outcome"] == "active"
    wrong = {"stage_id": ws["process"]["stages"][0]["id"]}  # a stage of another process
    assert client.patch(f"/pipeline-entries/{entry['id']}", json=wrong).status_code == 409
    with tenant_session(ws["tenant"]) as s:
        assert s.execute(text("SELECT count(*) FROM workspace.stage_moves")).scalar() == 3
    set_role(ws["tenant"], ws["user"], "tenant", ["candidates.view", "jobs.edit"])
    assert client.patch(f"/pipeline-entries/{entry['id']}", json=wrong).status_code == 403


def test_contacts_need_the_permission(client: TestClient) -> None:
    ws = setup(client, ALL)
    entry = add(client, job(client, ws), candidate=ASHA).json()
    set_role(ws["tenant"], ws["user"], "tenant", [p for p in ALL if p != "contacts.view"])
    detail = client.get(f"/candidates/{entry['candidate_id']}").json()
    assert detail["contacts"] is None and detail["has_contact"] is True


def test_scope_and_isolation(client: TestClient) -> None:
    ws = setup(client, ALL)
    sales = client.post("/business-units", json={"name": "Sales"}).json()["id"]
    entry = add(client, job(client, ws, bu_id=sales), candidate=ASHA).json()
    member = add_member(ws["tenant"])
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("UPDATE identity.memberships SET bu_id = :b WHERE user_id = :u"),
                  {"b": ws["bu"], "u": member})
    set_role(ws["tenant"], member, "bu", ["candidates.view", "pipeline.move", "feedback.give"])
    sign_in(client, member)  # Engineering only: the Sales job and its candidate are out of reach
    assert client.get(f"/candidates/{entry['candidate_id']}").status_code == 404
    assert client.get(f"/jobs/{entry['job_id']}/candidates").status_code == 404
    move = {"stage_id": entry["stage_id"]}
    assert client.patch(f"/pipeline-entries/{entry['id']}", json=move).status_code == 404
    assert client.post(f"/candidates/{entry['candidate_id']}/notes",
                       json={"body": "Hi"}).status_code == 404

    other = setup(client, ALL)  # another tenant sees nothing
    assert client.get(f"/candidates/{entry['candidate_id']}").status_code == 404
    assert client.get(f"/jobs/{entry['job_id']}/candidates").status_code == 404
    assert client.patch(f"/pipeline-entries/{entry['id']}", json=move).status_code == 404
    assert add(client, job(client, other), existing_id=entry["candidate_id"]).status_code == 404
    assert add(client, entry["job_id"], candidate=ASHA).status_code == 404
    assert client.post("/candidates/duplicates", json=ASHA).json() == []
