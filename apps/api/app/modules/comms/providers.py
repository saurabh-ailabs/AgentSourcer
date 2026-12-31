"""Recruiters' own mailboxes (ARCHITECTURE: candidate email goes through Gmail or Microsoft
365, not our transactional sender). OAuth code flow, sending, and reading a thread's replies.

'test' is a local mailbox: it delivers to Mailpit over SMTP and reads replies from Mailpit's
API. It is offered only while the app runs over http (never in production).

Nothing here logs addresses, subjects or bodies (no personal data in logs).
"""

import base64
import logging
import smtplib
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.modules.comms.schemas import Provider

logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs URLs, which hold addresses
transport: httpx.BaseTransport | None = None  # tests put a fake here

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
MS_LOGIN = "https://login.microsoftonline.com/common/oauth2/v2.0"
GRAPH = "https://graph.microsoft.com/v1.0/me"
SCOPES: dict[str, list[str]] = {
    # gmail.readonly is a restricted scope: Google's app verification is needed before
    # people outside the OAuth app's test users can connect.
    "google": ["https://www.googleapis.com/auth/gmail.send",
               "https://www.googleapis.com/auth/gmail.readonly"],
    "microsoft": ["offline_access", "User.Read", "Mail.Send", "Mail.Read"],
}


class Expired(Exception):
    """The mailbox's grant was revoked or ran out: the recruiter must connect it again."""


class Failed(Exception):
    """The provider refused or could not be reached; worth trying again later."""


@dataclass
class Tokens:
    access: str
    refresh: str | None
    expires_at: float


@dataclass
class Sent:
    message_id: str
    thread_id: str


@dataclass
class Inbound:
    message_id: str
    subject: str | None
    preview: str
    received_at: datetime


def client() -> httpx.Client:
    return httpx.Client(timeout=15.0, transport=transport)


def _creds(provider: str) -> tuple[str, str] | None:
    if provider == "google" and settings.google_client_id and settings.google_client_secret:
        return settings.google_client_id, settings.google_client_secret
    if (provider == "microsoft" and settings.microsoft_client_id
            and settings.microsoft_client_secret):
        return settings.microsoft_client_id, settings.microsoft_client_secret
    return None


def available() -> list[Provider]:
    out: list[Provider] = [p for p in ("google", "microsoft") if _creds(p)]
    if not settings.web_url.startswith("https://"):
        out.append("test")
    return out


def _redirect(provider: str) -> str:
    return f"{settings.web_url}/api/mailbox/callback/{provider}"


def auth_url(provider: Provider, state: str) -> str:
    creds = _creds(provider)
    assert creds
    q = {"client_id": creds[0], "redirect_uri": _redirect(provider), "response_type": "code",
         "scope": " ".join(SCOPES[provider]), "state": state}
    if provider == "google":  # a refresh token, so sequences can send while they're away
        return f"{GOOGLE_AUTH}?{urlencode({**q, 'access_type': 'offline', 'prompt': 'consent'})}"
    return f"{MS_LOGIN}/authorize?{urlencode({**q, 'response_mode': 'query'})}"


def _token_call(provider: str, form: dict[str, str]) -> Tokens:
    creds = _creds(provider)
    if not creds:
        raise Expired
    url = GOOGLE_TOKEN if provider == "google" else f"{MS_LOGIN}/token"
    try:
        with client() as c:
            r = c.post(url, data={**form, "client_id": creds[0], "client_secret": creds[1]})
    except httpx.HTTPError as e:
        raise Failed from e
    if r.status_code in (400, 401):  # invalid_grant: revoked, expired or a bad code
        raise Expired
    if r.status_code != 200:
        raise Failed
    j = r.json()
    return Tokens(j["access_token"], j.get("refresh_token") or form.get("refresh_token"),
                  time.time() + int(j.get("expires_in", 3600)))


def exchange(provider: Provider, code: str) -> tuple[str, Tokens]:
    """The code from the callback → (mailbox address, tokens)."""
    tokens = _token_call(provider, {"grant_type": "authorization_code", "code": code,
                                    "redirect_uri": _redirect(provider)})
    with client() as c:
        if provider == "google":
            r = c.get(f"{GMAIL}/profile", headers=_auth(tokens))
            email = r.json().get("emailAddress") if r.status_code == 200 else None
        else:
            r = c.get(GRAPH, headers=_auth(tokens))
            j = r.json() if r.status_code == 200 else {}
            email = j.get("mail") or j.get("userPrincipalName")
    if not email:
        raise Failed
    return str(email).lower(), tokens


def fresh(provider: Provider, tokens: Tokens) -> Tokens | None:
    """New tokens when the access token is about to run out, else None."""
    if tokens.expires_at > time.time() + 60:
        return None
    if not tokens.refresh:
        raise Expired
    return _token_call(provider, {"grant_type": "refresh_token", "refresh_token": tokens.refresh})


def _auth(tokens: Tokens) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens.access}"}


def _check(r: httpx.Response) -> dict[str, Any]:
    if r.status_code == 401:
        raise Expired
    if r.status_code >= 300:
        raise Failed
    return r.json() if r.content else {}


def send(provider: Provider, tokens: Tokens | None, sender: str, to: str, subject: str,
         body: str) -> Sent:
    """A plain-text email from the recruiter's mailbox. Each is its own thread."""
    try:
        if provider == "test":
            return _send_test(sender, to, subject, body)
        assert tokens
        with client() as c:
            if provider == "google":
                msg = EmailMessage()
                msg["To"], msg["Subject"] = to, subject
                msg.set_content(body)
                raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
                j = _check(c.post(f"{GMAIL}/messages/send", headers=_auth(tokens),
                                  json={"raw": raw}))
                return Sent(j["id"], j["threadId"])
            # Graph: a draft first, so we learn the conversation id, then send it.
            j = _check(c.post(f"{GRAPH}/messages", headers=_auth(tokens), json={
                "subject": subject, "body": {"contentType": "Text", "content": body},
                "toRecipients": [{"emailAddress": {"address": to}}]}))
            _check(c.post(f"{GRAPH}/messages/{j['id']}/send", headers=_auth(tokens)))
            return Sent(j["id"], j["conversationId"])
    except (httpx.HTTPError, OSError) as e:
        raise Failed from e


def _send_test(sender: str, to: str, subject: str, body: str) -> Sent:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg["Message-ID"] = mid = make_msgid(domain="test.local")
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.send_message(msg)
    return Sent(mid, mid)


def replies(provider: Provider, tokens: Tokens | None, mailbox: str, thread_id: str,
            subject: str, since: datetime, reply_from: str | None = None) -> list[Inbound]:
    """Messages in the thread that someone else wrote after `since` (the candidate's
    replies). The test mailbox has no threads: it matches Mailpit messages from `reply_from`
    to the mailbox titled 'Re: <subject>'."""
    try:
        with client() as c:
            if provider == "test":
                return _test_replies(c, mailbox, subject, since, reply_from)
            assert tokens
            if provider == "google":
                j = _check(c.get(f"{GMAIL}/threads/{thread_id}", headers=_auth(tokens),
                                 params={"format": "metadata", "metadataHeaders": "Subject"}))
                return [Inbound(m["id"], _header(m, "Subject"), m.get("snippet", ""), at)
                        for m in j.get("messages", [])
                        if "SENT" not in m.get("labelIds", [])
                        and (at := datetime.fromtimestamp(int(m["internalDate"]) / 1000, UTC))
                        > since]
            j = _check(c.get(f"{GRAPH}/messages", headers=_auth(tokens), params={
                "$filter": f"conversationId eq '{thread_id}'",
                "$select": "id,subject,bodyPreview,receivedDateTime,from"}))
            return [Inbound(m["id"], m.get("subject"), m.get("bodyPreview", ""), at)
                    for m in j.get("value", [])
                    if m.get("from", {}).get("emailAddress", {}).get("address", "").lower()
                    != mailbox
                    and (at := _when(m["receivedDateTime"])) > since]
    except httpx.HTTPError as e:
        raise Failed from e


def _test_replies(c: httpx.Client, mailbox: str, subject: str, since: datetime,
                  reply_from: str | None) -> list[Inbound]:
    if not reply_from:
        return []
    r = c.get(f"{settings.mailpit_url}/api/v1/messages", params={"limit": 200})
    if r.status_code != 200:
        raise Failed
    want = f"re: {subject}".lower()
    return [Inbound(m["ID"], m.get("Subject"), m.get("Snippet", ""), at)
            for m in r.json().get("messages", [])
            if (m.get("Subject") or "").lower() == want
            and (m.get("From") or {}).get("Address", "").lower() == reply_from.lower()
            and any(t.get("Address", "").lower() == mailbox for t in m.get("To") or [])
            and (at := _when(m["Created"])) > since]


def _header(m: dict[str, Any], name: str) -> str | None:
    for h in m.get("payload", {}).get("headers", []):
        if h.get("name") == name:
            return str(h.get("value"))
    return None


def _when(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
