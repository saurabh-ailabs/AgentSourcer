"""Notifications (PRD §5.7): events reach the right people, as they chose. Synthetic data only."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser, email_of
from app.api.test_bank import EVERYTHING
from app.api.test_candidates import ASHA, add, job
from app.api.test_jobs import OPEN, setup
from app.api.test_org import add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import create, set_role
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.compliance import service as compliance
from app.modules.llm import service as llm
from app.modules.notifications import service as notifications
from app.workers import dispatch_events

RECRUIT = ["candidates.view", "pipeline.move", "jobs.edit"]
PERMS = (*EVERYTHING, "integrations.manage")


def full_setup(client: TestClient) -> dict[str, Any]:
    """A workspace whose process has every template stage (so there is somewhere to move)."""
    ws = setup(client, PERMS)
    stages = client.get("/process-templates").json()[0]["stages"]
    ws["process"] = create(client, {"name": "Full", "visibility": "tenant",
                                    "stages": stages}).json()
    return ws


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


@pytest.fixture
def mails(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(notifications, "send_email",
                        lambda to, subject, body: sent.append((to, subject)))
    return sent


def to(mails: list[tuple[str, str]], user: Any) -> list[str]:
    """Subjects sent to one person (the dispatcher also sends other tests' waiting emails)."""
    return [subject for addr, subject in mails if addr == email_of(user)]


def bell(client: TestClient) -> dict[str, Any]:
    dispatch_events()
    r = client.get("/notifications")
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_moves_reach_the_jobs_owner_as_they_chose(client: TestClient,
                                                  mails: list[tuple[str, str]]) -> None:
    ws = full_setup(client)
    j = job(client, ws, title="Data Engineer")
    entry = add(client, j, candidate=ASHA).json()
    later = ws["process"]["stages"][1]["id"]
    assert client.patch(f"/pipeline-entries/{entry['id']}",
                        json={"stage_id": later}).status_code == 200
    assert bell(client)["unread"] == 0  # my own move tells me nothing

    member = add_member(ws["tenant"])
    set_role(ws["tenant"], member, "tenant", RECRUIT)
    sign_in(client, member)
    first = ws["process"]["stages"][0]["id"]
    assert client.patch(f"/pipeline-entries/{entry['id']}",
                        json={"stage_id": first}).status_code == 200
    sign_in(client, ws["user"])
    got = bell(client)
    assert got["unread"] == 1
    item = got["items"][0]
    assert item["type"] == "candidate_moved" and item["candidate_name"] == "Asha Rao"
    assert item["job_title"] == "Data Engineer" and item["actor_name"] == "Second User"
    assert item["stage_name"] == ws["process"]["stages"][0]["name"]
    assert to(mails, ws["user"]) == []  # moves are bell-only by default

    assert client.post("/notifications/read", json={"all": True}).status_code == 204
    assert bell(client)["unread"] == 0

    # Off in the bell, on by email: nothing new in the bell, one email.
    prefs = client.get("/settings/notifications").json()
    choices = [c | {"in_app": False, "email": True} if c["type"] == "candidate_moved" else c
               for c in prefs["choices"]]
    assert client.put("/settings/notifications",
                      json={"choices": choices, "email_digest": False}).status_code == 200
    sign_in(client, member)
    client.patch(f"/pipeline-entries/{entry['id']}", json={"stage_id": later})
    sign_in(client, ws["user"])
    assert bell(client)["unread"] == 0
    assert len(to(mails, ws["user"])) == 1 and "Asha Rao moved to" in to(mails, ws["user"])[0]

    # A digest holds the email until the daily send.
    client.put("/settings/notifications", json={"choices": choices, "email_digest": True})
    sign_in(client, member)
    client.patch(f"/pipeline-entries/{entry['id']}", json={"stage_id": first})
    dispatch_events()
    assert len(to(mails, ws["user"])) == 1
    assert notifications.send_emails(ws["tenant"], digest=True) == 1
    assert to(mails, ws["user"])[1] == "Your day: 1 update"

    # Defaults are for admins only.
    assert client.put("/settings/notifications/defaults",
                      json={"choices": []}).status_code == 403
    assert client.get("/settings/notifications").json()["defaults"] is None


def test_clash_applicant_sla_and_quota(client: TestClient,
                                       mails: list[tuple[str, str]],
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    ws = full_setup(client)
    mine = job(client, ws, title="Data Engineer", **OPEN)
    asha = add(client, mine, candidate=ASHA).json()
    member = add_member(ws["tenant"])
    set_role(ws["tenant"], member, "tenant", RECRUIT)
    sign_in(client, member)
    theirs = job(client, ws, title="Analyst")
    assert add(client, theirs, existing_id=asha["candidate_id"]).status_code == 201
    sign_in(client, ws["user"])
    item = bell(client)["items"][0]
    assert item["type"] == "candidate_clash" and item["job_title"] == "Analyst"

    with tenant_session(ws["tenant"]) as s:  # Asha has sat in the first stage too long
        s.execute(text("UPDATE workspace.stages SET sla_days = 2 WHERE id = :st"),
                  {"st": asha["stage_id"]})
        s.execute(text("UPDATE workspace.pipeline_entries SET stage_entered_at ="
                       " now() - interval '3 days' WHERE id = :e"), {"e": asha["id"]})
    assert notifications.sla_sweep(ws["tenant"]) == 1
    assert notifications.sla_sweep(ws["tenant"]) == 0  # once per stay in a stage
    assert bell(client)["items"][0]["type"] == "sla_breached"

    monkeypatch.setattr(settings, "llm_daily_tokens", 100)
    with tenant_session(ws["tenant"]) as s:
        llm._count(s, ws["tenant"], 50)
        llm._count(s, ws["tenant"], 35)  # crosses 80%
        llm._count(s, ws["tenant"], 5)
    assert [i["type"] for i in bell(client)["items"]][:1] == ["quota_80"]
    assert bell(client)["items"][0]["count"] == 80

    # Deleting the person takes their notifications with them.
    with tenant_session(ws["tenant"]) as s:
        compliance._forget(s, UUID(asha["candidate_id"]))
    assert {i["type"] for i in bell(client)["items"]} == {"quota_80"}


def test_other_tenants_see_nothing(client: TestClient) -> None:
    ws = full_setup(client)
    j = job(client, ws)
    entry = add(client, j, candidate=ASHA).json()
    member = add_member(ws["tenant"])
    set_role(ws["tenant"], member, "tenant", RECRUIT)
    sign_in(client, member)
    client.patch(f"/pipeline-entries/{entry['id']}",
                 json={"stage_id": ws["process"]["stages"][1]["id"]})
    sign_in(client, ws["user"])
    mine = bell(client)["items"]
    assert len(mine) == 1

    setup(client, PERMS)  # someone in another workspace
    assert bell(client) == {"unread": 0, "items": []}
    assert client.post("/notifications/read", json={"ids": [mine[0]["id"]]}).status_code == 204
    sign_in(client, ws["user"])
    assert bell(client)["unread"] == 1  # their read didn't touch mine
