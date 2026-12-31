"""Candidate email (PRD §15): templates, sending from a connected mailbox, sequences, replies,
the contact rule and the block list. Gmail and Mailpit are fakes behind httpx's mock
transport; every person is synthetic."""

import base64
import email
import json
import smtplib
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser, email_of
from app.api.test_bank import EVERYTHING
from app.api.test_candidates import ASHA, add, job
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_notifications import bell
from app.api.test_org import add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.comms import providers
from app.modules.comms import service as comms
from app.modules.notifications import service as notifications

PERMS = (*EVERYTHING, "comms.send", "users.manage")
ACCESS = "ya29.test-access"


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


@pytest.fixture
def gmail(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A fake Google: token exchange, profile, sending, and threads. Set "reply" to a thread
    id to give that thread one reply from the candidate."""
    state: dict[str, Any] = {"sent": [], "reply": None}
    monkeypatch.setattr(settings, "google_client_id", "test-client")
    monkeypatch.setattr(settings, "google_client_secret", "test-secret")

    def answer(req: httpx.Request) -> httpx.Response:
        if req.url.host == "oauth2.googleapis.com":
            form = dict(parse_qsl(req.content.decode()))
            if form.get("code") == "bad":
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": ACCESS, "expires_in": 3600,
                                             "refresh_token": "1//refresh-test"})
        if req.headers.get("Authorization") != f"Bearer {ACCESS}":
            return httpx.Response(401)
        path = req.url.path
        if path.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "Recruiter.Test@Example.com"})
        if path.endswith("/messages/send"):
            raw = json.loads(req.content)["raw"]
            state["sent"].append(email.message_from_bytes(base64.urlsafe_b64decode(raw)))
            n = len(state["sent"])
            return httpx.Response(200, json={"id": f"m{n}", "threadId": f"t{n}"})
        if "/threads/" in path:
            tid = path.rsplit("/", 1)[1]
            now = int(time.time() * 1000)
            msgs: list[dict[str, Any]] = [{"id": "m" + tid[1:], "labelIds": ["SENT"],
                                           "internalDate": str(now), "snippet": "Hi"}]
            if state["reply"] == tid:
                msgs.append({"id": "reply-1", "labelIds": ["INBOX"],
                             "internalDate": str(now + 5000), "snippet": "Sounds good, let's talk",
                             "payload": {"headers": [{"name": "Subject", "value": "Re: hi"}]}})
            return httpx.Response(200, json={"messages": msgs})
        return httpx.Response(404)

    monkeypatch.setattr(providers, "transport", httpx.MockTransport(answer))
    monkeypatch.setattr(notifications, "send_email", lambda to, subject, body: None)
    return state


def connect_gmail(client: TestClient) -> None:
    r = client.post("/me/mailbox/connect/google")
    assert r.status_code == 200, r.text
    state = parse_qs(urlparse(r.json()["url"]).query)["state"][0]
    r = client.get(f"/mailbox/callback/google?code=ok&state={state}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("?mailbox=connected")


def candidate(client: TestClient, ws: dict[str, Any]) -> tuple[str, str]:
    j = job(client, ws, title="Data Engineer")
    return j, add(client, j, candidate=ASHA).json()["candidate_id"]


def template(client: TestClient, **body: Any) -> str:
    r = client.post("/email-templates", json={"name": "Intro", "subject": "Hi", "body": "Hi",
                                              "visibility": "tenant", **body})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_templates_merge_fields_and_sharing(client: TestClient) -> None:
    ws = setup(client, PERMS)
    mine = template(client, visibility="private", body="Hi {{first_name}}")
    shared = template(client, name="Shared")
    bad = client.post("/email-templates", json={"name": "x", "subject": "{{salary}}",
                                                "body": "x"})
    assert bad.status_code == 422

    # Sequences are shared, so their steps must be shared templates.
    r = client.post("/sequences", json={"name": "Outreach",
                                        "steps": [{"template_id": mine, "delay_days": 0}]})
    assert r.status_code == 409 and r.json()["detail"] == "template_not_shared"
    q = client.post("/sequences", json={"name": "Outreach",
                                        "steps": [{"template_id": shared, "delay_days": 0}]})
    assert q.status_code == 201 and q.json()["steps"][0]["template_name"] == "Shared"
    assert client.delete(f"/email-templates/{shared}").json()["detail"] == "in_use"
    r = client.put(f"/email-templates/{shared}", json={"name": "Shared", "subject": "Hi",
                                                      "body": "Hi", "visibility": "private"})
    assert r.json()["detail"] == "in_use"

    other = add_member(ws["tenant"])
    set_role(ws["tenant"], other, "tenant", ["candidates.view", "comms.send"])
    sign_in(client, other)
    seen = client.get("/email-templates").json()
    assert [t["name"] for t in seen] == ["Shared"] and seen[0]["can_edit"] is False
    r = client.put(f"/email-templates/{shared}", json={"name": "Mine now", "subject": "Hi",
                                                      "body": "Hi", "visibility": "tenant"})
    assert r.status_code == 403
    assert client.put(f"/email-templates/{mine}", json={
        "name": "x", "subject": "x", "body": "x", "visibility": "tenant"}).status_code == 404


def test_send_from_gmail_and_read_the_reply(client: TestClient, gmail: dict[str, Any]) -> None:
    ws = setup(client, PERMS)
    j, asha = candidate(client, ws)
    ctx = client.get(f"/candidates/{asha}/emails").json()
    assert ctx["can_send"] is False and ctx["reason"] == "no_mailbox"

    connect_gmail(client)
    box = client.get("/me/mailbox").json()
    assert box["mailbox"] == {"provider": "google", "email": "recruiter.test@example.com",
                              "status": "active", "calendar": True}
    with tenant_session(ws["tenant"]) as s:  # tokens are stored encrypted
        blob = s.execute(text("SELECT tokens_encrypted FROM comms.mailbox_connections")
                         ).scalar_one()
    assert ACCESS.encode() not in bytes(blob)

    t = template(client, subject="{{job_title}} at {{company_name}}",
                 body="Hi {{first_name}}, I'm {{sender_name}}.")
    d = client.post(f"/candidates/{asha}/emails/draft", json={"template_id": t, "job_id": j})
    assert d.json()["subject"] == f"Data Engineer at ws-{ws['tenant']}"
    assert d.json()["body"].startswith("Hi Asha, I'm ")

    r = client.post(f"/candidates/{asha}/emails", json={
        "subject": "About {{job_title}}", "body": "Hi {{first_name}}", "job_id": j})
    assert r.status_code == 201, r.text
    assert r.json()["subject"] == "About Data Engineer" and r.json()["job_title"] == "Data Engineer"
    sent = gmail["sent"][0]
    assert sent["To"] == "asha.rao@example.com" and "Hi Asha" in sent.get_payload()
    with tenant_session(ws["tenant"]) as s:
        assert s.execute(text("SELECT last_contacted_at FROM bank.candidates")).scalar()

    gmail["reply"] = "t1"
    assert comms.check_replies(ws["tenant"]) == 1
    assert comms.check_replies(ws["tenant"]) == 0  # already saved
    msgs = client.get(f"/candidates/{asha}/emails").json()["messages"]
    assert [(m["direction"], m["body_preview"]) for m in msgs] == [
        ("inbound", "Sounds good, let's talk"), ("outbound", "Hi Asha")]
    item = next(n for n in bell(client)["items"] if n["type"] == "candidate_replied")
    assert item["candidate_name"] == "Asha Rao" and item["job_title"] == "Data Engineer"

    # A revoked grant marks the mailbox expired; sending says so.
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("UPDATE comms.mailbox_connections SET tokens_encrypted = NULL"))
    r = client.post(f"/candidates/{asha}/emails", json={"subject": "x", "body": "x"})
    assert r.status_code == 409 and r.json()["detail"] == "mailbox_expired"
    assert client.get("/me/mailbox").json()["mailbox"]["status"] == "expired"


def test_sequence_steps_and_a_reply_stops_it(client: TestClient, gmail: dict[str, Any]) -> None:
    ws = setup(client, PERMS)
    j, asha = candidate(client, ws)
    connect_gmail(client)
    first = template(client, subject="{{job_title}}", body="Hi {{first_name}}")
    second = template(client, name="Follow-up", body="Following up")
    q = client.post("/sequences", json={"name": "Outreach", "steps": [
        {"template_id": first, "delay_days": 0},
        {"template_id": second, "delay_days": 3}]}).json()

    r = client.post(f"/candidates/{asha}/sequences", json={"sequence_id": q["id"]})
    assert r.json()["detail"] == "needs_job"  # the first email names the job
    r = client.post(f"/candidates/{asha}/sequences", json={"sequence_id": q["id"], "job_id": j})
    assert r.status_code == 201 and r.json()["status"] == "active"
    again = client.post(f"/candidates/{asha}/sequences", json={"sequence_id": q["id"],
                                                               "job_id": j})
    assert again.json()["detail"] == "already_enrolled"

    assert comms.send_due(ws["tenant"]) == 1
    assert gmail["sent"][0]["Subject"] == "Data Engineer"
    assert comms.send_due(ws["tenant"]) == 0  # the next step waits 3 days
    e = client.get(f"/candidates/{asha}/emails").json()["enrollments"][0]
    assert e["next_step_position"] == 2 and e["steps"] == 2
    assert datetime.fromisoformat(e["next_send_at"]) > datetime.now(UTC) + timedelta(days=2)

    with tenant_session(ws["tenant"]) as s:  # due now, but the sequence is turned off
        s.execute(text("UPDATE comms.sequence_enrollments SET next_send_at = now()"))
    body = {"name": "Outreach", "active": False, "steps": [
        {"template_id": first, "delay_days": 0}, {"template_id": second, "delay_days": 3}]}
    assert client.put(f"/sequences/{q['id']}", json=body).status_code == 200
    assert comms.send_due(ws["tenant"]) == 0
    assert client.put(f"/sequences/{q['id']}", json={**body, "active": True}).status_code == 200

    gmail["reply"] = "t1"  # they answer before the follow-up
    assert comms.check_replies(ws["tenant"]) == 1
    assert comms.send_due(ws["tenant"]) == 0
    e = client.get(f"/candidates/{asha}/emails").json()["enrollments"][0]
    assert e["status"] == "stopped_reply"
    assert client.delete(f"/sequences/{q['id']}").json()["detail"] == "in_use"


def test_contact_rule_and_block_list(client: TestClient, gmail: dict[str, Any]) -> None:
    ws = setup(client, PERMS)
    _, asha = candidate(client, ws)
    connect_gmail(client)
    assert client.post(f"/candidates/{asha}/emails",
                       json={"subject": "Hi", "body": "Hi"}).status_code == 201

    other = add_member(ws["tenant"])
    set_role(ws["tenant"], other, "tenant", [p for p in PERMS if p != "users.manage"])
    sign_in(client, other)
    connect_gmail(client)
    ctx = client.get(f"/candidates/{asha}/emails").json()
    assert ctx["rule"] == "warn" and ctx["can_send"] is True  # warned, may still write
    assert ctx["recent"]["mine"] is False and ctx["recent"]["by_name"]
    assert client.put("/settings/contact-rule",
                      json={"rule": "block", "days": 14}).status_code == 403

    sign_in(client, ws["user"])
    assert client.put("/settings/contact-rule", json={"rule": "block", "days": 14}).json() == {
        "rule": "block", "days": 14}
    sign_in(client, other)
    r = client.post(f"/candidates/{asha}/emails", json={"subject": "Hi", "body": "Hi"})
    assert r.status_code == 409 and r.json()["detail"] == "recently_contacted"

    sign_in(client, ws["user"])  # the owner may write again; not once they're blocked
    assert client.get(f"/candidates/{asha}/emails").json()["can_send"] is True
    assert client.post("/settings/privacy/blocks", json={
        "kind": "email", "value": ASHA["email"]}).status_code == 204
    assert client.get(f"/candidates/{asha}/emails").json()["reason"] == "suppressed"


def test_local_test_mailbox(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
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
    _, asha = candidate(client, ws)
    assert "test" in client.get("/me/mailbox").json()["providers"]
    assert client.post("/me/mailbox/test").json()["mailbox"]["email"] == email_of(ws["user"])
    client.post(f"/candidates/{asha}/emails", json={"subject": "Coffee?", "body": "Hi"})
    assert sent[0]["To"] == "asha.rao@example.com" and sent[0]["From"] == email_of(ws["user"])

    later = (datetime.now(UTC) + timedelta(seconds=5)).isoformat()
    mailpit = {"messages": [
        {"ID": "mp-1", "Subject": "Re: Coffee?", "Snippet": "Yes please", "Created": later,
         "From": {"Address": "asha.rao@example.com"}, "To": [{"Address": email_of(ws["user"])}]},
        {"ID": "mp-2", "Subject": "Re: Coffee?", "Snippet": "Not them", "Created": later,
         "From": {"Address": "someone.else@example.com"},
         "To": [{"Address": email_of(ws["user"])}]}]}
    monkeypatch.setattr(providers, "transport",
                        httpx.MockTransport(lambda req: httpx.Response(200, json=mailpit)))
    assert comms.check_replies(ws["tenant"]) == 1

    assert client.delete("/me/mailbox").json()["mailbox"] is None
    assert client.get(f"/candidates/{asha}/emails").json()["reason"] == "no_mailbox"


def test_other_workspace_gets_not_found(client: TestClient, gmail: dict[str, Any]) -> None:
    ws = setup(client, PERMS)
    j, asha = candidate(client, ws)
    connect_gmail(client)
    t = template(client)
    q = client.post("/sequences", json={"name": "Outreach",
                                        "steps": [{"template_id": t, "delay_days": 1}]}).json()
    e = client.post(f"/candidates/{asha}/sequences", json={"sequence_id": q["id"],
                                                           "job_id": j}).json()

    theirs = setup(client, PERMS)
    _, own = candidate(client, theirs)
    connect_gmail(client)
    assert client.get("/email-templates").json() == []
    assert client.get("/sequences").json() == []
    assert client.get(f"/candidates/{asha}/emails").status_code == 404
    assert client.post(f"/candidates/{asha}/emails",
                       json={"subject": "x", "body": "x"}).status_code == 404
    assert client.post(f"/candidates/{own}/emails/draft",
                       json={"template_id": t}).status_code == 404
    assert client.put(f"/email-templates/{t}", json={"name": "x", "subject": "x", "body": "x",
                                                    "visibility": "tenant"}).status_code == 404
    assert client.put(f"/sequences/{q['id']}", json={
        "name": "x", "steps": [{"template_id": t, "delay_days": 0}]}).status_code == 404
    assert client.post(f"/sequence-enrollments/{e['id']}/stop").status_code == 404
    assert client.post(f"/candidates/{own}/sequences",
                       json={"sequence_id": q["id"]}).status_code == 404
