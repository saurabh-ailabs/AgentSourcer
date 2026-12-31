"""Interviews (PRD §15 calendar): booked on the organiser's calendar with a Google Meet or Teams
link, a pasted link, a place or a phone call; moved, cancelled and closed by the organiser.
Google Calendar is a fake behind httpx's mock transport; every person is synthetic."""

import json
import smtplib
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import email_of
from app.api.test_comms import PERMS, candidate, connect_gmail
from app.api.test_comms import client as client  # noqa: F401 (fixture)
from app.api.test_comms import gmail as gmail  # noqa: F401 (fixture)
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.core.tenant import tenant_session
from app.modules.comms import providers

START = (datetime.now(UTC) + timedelta(days=3)).replace(hour=10, minute=0, second=0,
                                                       microsecond=0)


@pytest.fixture
def gcal(gmail: dict[str, Any]) -> dict[str, Any]:  # noqa: F811
    """Google Calendar on top of the fake Gmail: every call is kept in "calls"; set "busy"
    to an address to make that calendar busy."""
    state: dict[str, Any] = {"calls": [], "busy": None}
    mail = providers.transport.handler  # type: ignore[union-attr]

    def answer(req: httpx.Request) -> httpx.Response:
        if not req.url.path.startswith("/calendar/v3"):
            return mail(req)  # type: ignore[no-any-return]
        body: Any = json.loads(req.content) if req.content else None
        state["calls"].append((req.method, req.url.path, dict(req.url.params), body))
        if req.url.path.endswith("/freeBusy"):
            return httpx.Response(200, json={"calendars": {
                i["id"]: {"busy": [{"start": "x"}] if i["id"] == state["busy"] else []}
                for i in body["items"]}})
        if req.method == "POST":
            return httpx.Response(200, json={"id": "ev1",
                                             "hangoutLink": "https://meet.google.com/abc-defg"})
        if req.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json={"id": "ev1"})

    providers.transport = httpx.MockTransport(answer)
    return state


def booking(job: str, *interviewers: str, **body: Any) -> dict[str, Any]:
    return {"job_id": job, "title": "Interview: Asha Rao", "starts_at": START.isoformat(),
            "duration_minutes": 45, "interviewer_ids": list(interviewers),
            "meeting": "google_meet", "notes": "System design round", **body}


def test_book_move_and_cancel_on_google_calendar(client: TestClient,  # noqa: F811
                                                 gcal: dict[str, Any]) -> None:
    ws = setup(client, PERMS)
    j, asha = candidate(client, ws)
    panel_id = add_member(ws["tenant"])
    panel = str(panel_id)
    assert client.get(f"/candidates/{asha}/interviews").json()["reason"] == "no_mailbox"

    # A mailbox connected before interviews existed has no calendar access.
    connect_gmail(client)
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("UPDATE comms.mailbox_connections SET scopes = '{gmail.send}'"))
    assert client.get("/me/mailbox").json()["mailbox"]["calendar"] is False
    assert client.get(f"/candidates/{asha}/interviews").json()["reason"] == "no_calendar"
    connect_gmail(client)
    ctx = client.get(f"/candidates/{asha}/interviews").json()
    assert ctx["can_schedule"] and ctx["candidate_email"]
    assert ctx["meetings"] == ["google_meet", "link", "in_person", "phone"]

    r = client.post(f"/candidates/{asha}/interviews", json=booking(j, panel, meeting="teams"))
    assert r.status_code == 409 and r.json()["detail"] == "meeting_unavailable"
    bad = booking(j, meeting="link", location="meet.example.com/x")
    assert client.post(f"/candidates/{asha}/interviews", json=bad).status_code == 422
    r = client.post(f"/candidates/{asha}/interviews", json=booking(j, panel))
    assert r.status_code == 201, r.text
    iv = r.json()
    assert iv["location_or_link"] == "https://meet.google.com/abc-defg" and iv["on_calendar"]
    assert iv["job_title"] == "Data Engineer" and iv["can_edit"]
    method, path, params, body = gcal["calls"][-1]
    assert (method, path) == ("POST", "/calendar/v3/calendars/primary/events")
    assert params == {"sendUpdates": "all", "conferenceDataVersion": "1"}
    assert body["conferenceData"]["createRequest"]["conferenceSolutionKey"]["type"] \
        == "hangoutsMeet"
    assert sorted(a["email"] for a in body["attendees"]) == sorted(
        ["asha.rao@example.com", email_of(panel_id).lower()])
    assert body["end"]["dateTime"] == (START + timedelta(minutes=45)).strftime(
        "%Y-%m-%dT%H:%M:%S")

    # The panel member is taken at that time: booked here, then busy on their calendar.
    avail = {"starts_at": START.isoformat(), "duration_minutes": 30, "interviewer_ids": [panel]}
    a = client.post(f"/candidates/{asha}/interviews/availability", json=avail).json()
    assert a == {"busy": [panel], "calendar_checked": True}
    a = client.post(f"/candidates/{asha}/interviews/availability",
                    json={**avail, "exclude": iv["id"]}).json()
    assert a["busy"] == []
    gcal["busy"] = email_of(panel_id).lower()
    a = client.post(f"/candidates/{asha}/interviews/availability",
                    json={**avail, "exclude": iv["id"]}).json()
    assert a["busy"] == [panel]

    # Moving it keeps the Meet link and the kind of meeting.
    later = START + timedelta(days=1)
    r = client.put(f"/interviews/{iv['id']}", json=booking(j, meeting="phone",
                                                           starts_at=later.isoformat()))
    assert r.status_code == 200, r.text
    assert r.json()["meeting"] == "google_meet" and r.json()["interviewers"] == []
    assert r.json()["location_or_link"] == "https://meet.google.com/abc-defg"
    method, path, params, body = gcal["calls"][-1]
    assert (method, path, params) == ("PATCH", "/calendar/v3/calendars/primary/events/ev1",
                                      {"sendUpdates": "all"})
    assert "conferenceData" not in body

    # Only the organiser changes it.
    set_role(ws["tenant"], panel_id, "tenant", list(PERMS))
    organiser = ws["user"]
    sign_in(client, panel_id)
    assert client.get(f"/candidates/{asha}/interviews").json()["interviews"][0]["can_edit"] \
        is False
    assert client.post(f"/interviews/{iv['id']}/cancel").status_code == 403
    sign_in(client, organiser)

    r = client.post(f"/interviews/{iv['id']}/cancel")
    assert r.json()["status"] == "cancelled"
    assert gcal["calls"][-1][:2] == ("DELETE", "/calendar/v3/calendars/primary/events/ev1")
    assert client.post(f"/interviews/{iv['id']}/cancel").json()["detail"] == "not_scheduled"
    r = client.post(f"/interviews/{iv['id']}/outcome", json={"status": "completed"})
    assert r.status_code == 409


def test_test_mailbox_emails_the_invitation(client: TestClient,  # noqa: F811
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []

    class FakeSmtp:
        def __init__(self, *a: Any, **k: Any) -> None: ...
        def __enter__(self) -> "FakeSmtp":
            return self
        def __exit__(self, *a: Any) -> None: ...
        def send_message(self, msg: Any) -> None:
            sent.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    ws = setup(client, PERMS)
    j, asha = candidate(client, ws)
    client.post("/me/mailbox/test")
    assert client.get(f"/candidates/{asha}/interviews").json()["meetings"] == [
        "google_meet", "teams", "link", "in_person", "phone"]
    r = client.post(f"/candidates/{asha}/interviews",
                    json=booking(j, meeting="teams", invite_candidate=True))
    assert r.status_code == 201, r.text
    assert r.json()["location_or_link"].startswith("https://meet.test.local/")
    assert sent[0]["To"] == "asha.rao@example.com"
    assert sent[0]["Subject"] == "Invitation: Interview: Asha Rao"

    r = client.post(f"/candidates/{asha}/interviews", json=booking(
        j, meeting="in_person", location="Floor 3, Room Cedar", invite_candidate=False))
    assert r.json()["location_or_link"] == "Floor 3, Room Cedar"
    r = client.post(f"/interviews/{r.json()['id']}/outcome", json={"status": "no_show"})
    assert r.json()["status"] == "no_show"
    statuses = [i["status"] for i in client.get(f"/candidates/{asha}/interviews").json()[
        "interviews"]]
    assert sorted(statuses) == ["no_show", "scheduled"]


def test_other_workspace_gets_not_found(client: TestClient,  # noqa: F811
                                        gcal: dict[str, Any]) -> None:
    ws = setup(client, PERMS)
    j, asha = candidate(client, ws)
    connect_gmail(client)
    iv = client.post(f"/candidates/{asha}/interviews", json=booking(j)).json()

    theirs = setup(client, PERMS)
    own_job, _ = candidate(client, theirs)
    connect_gmail(client)
    assert client.get(f"/candidates/{asha}/interviews").status_code == 404
    assert client.post(f"/candidates/{asha}/interviews",
                       json=booking(own_job)).status_code == 404
    assert client.post(f"/candidates/{asha}/interviews/availability", json={
        "starts_at": START.isoformat(), "duration_minutes": 30,
        "interviewer_ids": []}).status_code == 404
    assert client.put(f"/interviews/{iv['id']}", json=booking(own_job)).status_code == 404
    assert client.post(f"/interviews/{iv['id']}/cancel").status_code == 404
    assert client.post(f"/interviews/{iv['id']}/outcome",
                       json={"status": "completed"}).status_code == 404
