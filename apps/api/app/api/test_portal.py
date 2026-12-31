"""Candidate portal (PRD §15): a recruiter emails a private link; the candidate confirms their
details, finishes an assessment and picks an offered time, with no account. Gmail and Google
Calendar are fakes; every person is synthetic."""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_comms import PERMS, candidate, connect_gmail
from app.api.test_comms import client as client  # noqa: F401 (fixture)
from app.api.test_comms import gmail as gmail  # noqa: F401 (fixture)
from app.api.test_interviews import gcal as gcal  # noqa: F401 (fixture)
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_notifications import bell
from app.api.test_org import add_member
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.core.tenant import tenant_session

SOON = (datetime.now(UTC) + timedelta(days=4)).replace(minute=0, second=0, microsecond=0)
PDF = b"%PDF-1.4\n% synthetic resume\n"


def invite(client: TestClient, asha: str, j: str, **body: Any) -> Any:  # noqa: F811
    return client.post(f"/candidates/{asha}/portal", json={"job_id": j, **body})


def link_in(mail: Any) -> str:
    found = re.search(r"/portal/(\S+)", mail.get_payload(decode=True).decode())
    assert found
    return found.group(1)


def test_invite_then_every_step(client: TestClient, gmail: dict[str, Any],  # noqa: F811
                                gcal: dict[str, Any]) -> None:  # noqa: F811
    ws = setup(client, PERMS)
    j, asha = candidate(client, ws)
    panel = str(add_member(ws["tenant"]))
    assert client.get(f"/candidates/{asha}/portal").json()["reason"] == "no_mailbox"
    connect_gmail(client)
    ctx = client.get(f"/candidates/{asha}/portal").json()
    assert ctx["can_invite"] and ctx["meetings"][0] == "google_meet"

    assert invite(client, asha, j, ask_details=False).status_code == 422  # no steps
    past = {"times": [(datetime.now(UTC) - timedelta(hours=1)).isoformat()],
            "duration_minutes": 30, "meeting": "google_meet"}
    assert invite(client, asha, j, slots=past).json()["detail"] == "slot_in_past"

    slots = {"times": [SOON.isoformat(), (SOON + timedelta(days=1)).isoformat()],
             "duration_minutes": 30, "interviewer_ids": [panel], "meeting": "google_meet"}
    r = invite(client, asha, j, assessment_name="SQL test",
               assessment_url="https://tests.example.com/a/1", slots=slots,
               message="Great speaking with you.")
    assert r.status_code == 201, r.text
    sent = r.json()
    assert sent["state"] == "open" and len(sent["slot_times"]) == 2
    mail = gmail["sent"][-1]
    assert mail["To"] == "asha.rao@example.com" and "Great speaking with you." in str(mail)
    token = link_in(mail)
    emails = client.get(f"/candidates/{asha}/emails").json()["messages"]
    assert "[portal link]" in emails[0]["body_preview"] and token not in emails[0]["body_preview"]

    view = client.get(f"/public/portal/{token}").json()
    assert view["first_name"] == "Asha" and view["job_title"] == "Data Engineer"
    assert view["details"]["done"] is False and view["assessment"]["name"] == "SQL test"
    assert [s["starts_at"][:13] for s in view["interview"]["slots"]] == [
        SOON.isoformat()[:13], (SOON + timedelta(days=1)).isoformat()[:13]]
    assert "phone" not in json.dumps(view["details"])  # contacts are never shown back

    details = {"full_name": "Asha Rao", "phone": "+91 98200 00001",
               "current_title": "Senior Data Engineer", "consent": False}
    r = client.post(f"/public/portal/{token}/details", data={"data": json.dumps(details)})
    assert r.json()["detail"] == "consent_required"
    r = client.post(f"/public/portal/{token}/details",
                    data={"data": json.dumps({**details, "consent": True})},
                    files={"resume": ("asha.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["details"] == {"done": True, "full_name": "Asha Rao",
                                   "current_title": "Senior Data Engineer",
                                   "current_company": "Acme"}  # kept: left empty
    with tenant_session(ws["tenant"]) as s:
        assert set(s.execute(text("SELECT field FROM bank.candidate_changes"
                                  " WHERE source = 'portal'")).scalars()) \
            == {"phone", "current_title"}
        assert s.execute(text("SELECT count(*) FROM bank.candidate_files")).scalar() == 1

    assert client.post(f"/public/portal/{token}/assessment").json()["assessment"]["done"]
    slot = view["interview"]["slots"][0]["id"]
    r = client.post(f"/public/portal/{token}/slot", json={"slot_id": slot})
    assert r.status_code == 200, r.text
    assert r.json()["interview"]["booked"]["where"] == "https://meet.google.com/abc-defg"
    assert r.json()["state"] == "completed"
    method, path, _, body = gcal["calls"][-1]
    assert method == "POST" and path.endswith("/events")
    assert "asha.rao@example.com" in [a["email"] for a in body["attendees"]]

    with tenant_session(ws["tenant"]) as s:
        stage = s.execute(text(
            "SELECT e.stage_id, su.category FROM workspace.pipeline_entries e"
            " JOIN workspace.statuses su ON su.id = e.status_id")).one()
        has = s.execute(text("SELECT EXISTS (SELECT 1 FROM workspace.statuses WHERE"
                             " stage_id = :st AND category = 'in_progress')"),
                        {"st": stage.stage_id}).scalar()
    assert stage.category == ("in_progress" if has else "not_started")
    steps = [n for n in bell(client)["items"] if n["type"] == "portal_step"]
    assert len(steps) == 3 and steps[0]["candidate_name"] == "Asha Rao"
    ctx = client.get(f"/candidates/{asha}/portal").json()
    assert ctx["invites"][0]["state"] == "completed" and ctx["invites"][0]["picked_at"]
    exported = client.get(f"/candidates/{asha}/export").json()["portal_invites"]
    assert exported[0]["consent_version"] and exported[0]["details_at"]

    # A new invite replaces the old link.
    again = invite(client, asha, j)
    assert again.status_code == 201
    old = client.get(f"/public/portal/{token}").json()
    assert old["state"] == "revoked" and old["details"] is None
    new = link_in(gmail["sent"][-1])
    assert client.post(f"/public/portal/{token}/assessment").json()["detail"] == "link_closed"
    assert client.post(f"/portal-invites/{again.json()['id']}/revoke").json()["state"] \
        == "revoked"
    assert client.get(f"/public/portal/{new}").json()["state"] == "revoked"


def test_expired_and_unknown_links(client: TestClient, gmail: dict[str, Any]) -> None:  # noqa: F811
    ws = setup(client, PERMS)
    j, asha = candidate(client, ws)
    connect_gmail(client)
    invite(client, asha, j)
    token = link_in(gmail["sent"][-1])
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("UPDATE comms.portal_invites SET expires_at = now() - interval '1 day'"))
    assert client.get(f"/public/portal/{token}").json()["state"] == "expired"
    r = client.post(f"/public/portal/{token}/details",
                    data={"data": json.dumps({"full_name": "x", "consent": True})})
    assert r.json()["detail"] == "link_closed"
    assert client.get("/public/portal/short").status_code == 404
    assert client.get(f"/public/portal/{token[:32]}{'x' * 32}").status_code == 404
    assert client.get(f"/public/portal/{'0' * 32}{token[32:]}").status_code == 404


def test_other_workspace_gets_not_found(client: TestClient,  # noqa: F811
                                        gmail: dict[str, Any]) -> None:  # noqa: F811
    ws = setup(client, PERMS)
    j, asha = candidate(client, ws)
    connect_gmail(client)
    sent = invite(client, asha, j).json()

    theirs = setup(client, PERMS)
    own_job, _ = candidate(client, theirs)
    connect_gmail(client)
    assert client.get(f"/candidates/{asha}/portal").status_code == 404
    assert invite(client, asha, own_job).status_code == 404
    assert client.post(f"/portal-invites/{sent['id']}/revoke").status_code == 404
