"""Notifications (PRD §5.7): domain events become bell items and emails for the people they
concern, as each person chose (else the workspace's defaults, else ours). The module's only
entry point.

Rows hold ids only; names are looked up when shown, so a deleted candidate leaves nothing.
"""

import json
import logging
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core.config import settings
from app.core.events import Event
from app.core.mail import send_email
from app.core.tenant import tenant_session
from app.modules.bank import service as bank
from app.modules.identity import service as identity
from app.modules.identity.service import CurrentSession, Forbidden
from app.modules.notifications.schemas import (
    TYPES,
    Choice,
    DefaultsIn,
    Inbox,
    Notification,
    NotificationType,
    Preferences,
    PreferencesIn,
    ReadIn,
)
from app.modules.workspace import service as workspace

log = logging.getLogger(__name__)

# Ours, before a workspace sets its own: everything in the bell; email for what needs a person.
_EMAIL_OFF: set[str] = {"import_finished", "candidate_moved", "candidate_clash"}
SHOWN = 30  # shortcut: the latest 30 in the bell, no paging; add "older" when someone asks


def _tenant(current: CurrentSession) -> UUID:
    if current.tenant_id is None:
        raise Forbidden
    return current.tenant_id


# --- From events ---------------------------------------------------------------------------

def _wanted(s: Session, users: set[UUID], type_: str) -> dict[UUID, tuple[bool, bool]]:
    """(in_app, email) per user for one type: their choice, else the workspace's, else ours."""
    rows = s.execute(text("SELECT user_id, in_app, email FROM notifications.preferences"
                          " WHERE type = :t AND user_id = ANY(:u)"),
                     {"t": type_, "u": list(users)}).all()
    mine = {r.user_id: (r.in_app, r.email) for r in rows}
    d = s.execute(text("SELECT in_app, email FROM notifications.tenant_defaults WHERE type = :t"),
                  {"t": type_}).first()
    default = (d.in_app, d.email) if d else (True, type_ not in _EMAIL_OFF)
    return {u: mine.get(u, default) for u in users}


def _notify(s: Session, users: set[UUID | None], type_: NotificationType, **payload: Any) -> None:
    people = {u for u in users if u}
    if not people:
        return
    for user, (in_app, email) in _wanted(s, people, type_).items():
        if not (in_app or email):
            continue
        # Email-only still makes a row (kept out of the bell), so the email has its source.
        s.execute(text(
            "INSERT INTO notifications.notifications (id, tenant_id, user_id, type, payload,"
            " in_app, email) VALUES (:id, core.current_tenant_id(), :u, :t,"
            " CAST(:p AS jsonb), :shown, :e)"),
            {"id": uuid7(), "u": user, "t": type_, "p": json.dumps(payload, default=str),
             "e": "pending" if email else "none", "shown": in_app})


def _owner(s: Session, job_id: UUID) -> UUID | None:
    jobs = workspace.job_basics(s, [job_id])
    return jobs[0].owner_id if jobs else None


def handle(event: Event) -> None:
    """One domain event, inside its tenant. Unknown types are ignored."""
    p = event.payload
    with tenant_session(event.tenant_id) as s:
        match event.type:
            case "sourcing.run_finished":
                _notify(s, {UUID(p["user_id"])}, "run_finished", run_id=p["run_id"],
                        job_id=p["job_id"], status=p["status"], count=p.get("found"))
            case "intake.import_finished" | "intake.resume_finished":
                _notify(s, {UUID(p["user_id"])}, "import_finished",
                        kind="excel" if event.type == "intake.import_finished" else "resume",
                        import_id=p.get("import_id"), job_id=p.get("job_id"),
                        status=p["status"])
            case "pipeline.moved":
                owner = _owner(s, UUID(p["job_id"]))
                if owner and str(owner) != p["actor_id"]:
                    _notify(s, {owner}, "candidate_moved", job_id=p["job_id"],
                            candidate_id=p["candidate_id"], actor_id=p["actor_id"],
                            stage_name=p["stage_name"])
            case "pipeline.added":
                job = UUID(p["job_id"])
                others = workspace.active_job_owners(s, UUID(p["candidate_id"]), job)
                skip = {p.get("actor_id"), str(_owner(s, job))}
                owners = {owner for _, owner in others if str(owner) not in skip}
                _notify(s, set(owners), "candidate_clash", job_id=job,
                        candidate_id=p["candidate_id"], actor_id=p.get("actor_id"))
            case "comms.replied":
                _notify(s, {UUID(p["user_id"])}, "candidate_replied", job_id=p.get("job_id"),
                        candidate_id=p["candidate_id"])
            case "comms.portal":
                _notify(s, {UUID(p["user_id"])}, "portal_step", job_id=p.get("job_id"),
                        candidate_id=p["candidate_id"])
            case "application.received":
                _notify(s, {_owner(s, UUID(p["job_id"]))}, "new_applicant",
                        job_id=p["job_id"], candidate_id=p["candidate_id"])
            case "llm.quota":
                _notify(s, set(identity.holders(s, "integrations.manage")),
                        "quota_100" if p["percent"] >= 100 else "quota_80", count=p["percent"])


def sla_sweep(tenant_id: UUID) -> int:
    """Owners hear once about each candidate past their stage's time limit (hourly)."""
    with tenant_session(tenant_id) as s:
        # shortcut: every past SLA notice in memory; use a NOT EXISTS join past ~100k of them.
        told = set(s.execute(text(
            "SELECT payload->>'entry_id' || '@' || (payload->>'since') FROM"
            " notifications.notifications WHERE type = 'sla_breached'")).scalars())
        n = 0
        for b in workspace.sla_breaches(s):
            since = b.since.isoformat()
            if f"{b.entry_id}@{since}" not in told:
                _notify(s, {b.owner_id}, "sla_breached", entry_id=b.entry_id, since=since,
                        job_id=b.job_id, candidate_id=b.candidate_id, stage_name=b.stage_name)
                n += 1
        return n


# --- The bell ------------------------------------------------------------------------------

def _uid(p: dict[str, Any], key: str) -> UUID | None:
    return UUID(p[key]) if p.get(key) else None


def _views(s: Session, rows: list[Any]) -> list[Notification]:
    def ids(key: str) -> list[UUID]:
        return list({UUID(r.payload[key]) for r in rows if r.payload.get(key)})
    people = bank.cards(s, ids("candidate_id"))
    jobs = {j.id: j.title for j in workspace.job_basics(s, ids("job_id"))}
    actors = identity.names(s, ids("actor_id"))
    out = []
    for r in rows:
        p = r.payload
        job, cand, actor = _uid(p, "job_id"), _uid(p, "candidate_id"), _uid(p, "actor_id")
        out.append(Notification(
            id=r.id, type=r.type, created_at=r.created_at, read=r.read_at is not None,
            job_id=job, job_title=jobs.get(job) if job else None,
            candidate_id=cand if cand in people else None,
            candidate_name=people[cand].full_name if cand in people else None,
            actor_name=actors.get(actor) if actor else None, stage_name=p.get("stage_name"),
            run_id=_uid(p, "run_id"), import_id=_uid(p, "import_id"), kind=p.get("kind"),
            status=p.get("status"), count=p.get("count")))
    return out


def inbox(current: CurrentSession) -> Inbox:
    with tenant_session(_tenant(current)) as s:
        rows = s.execute(text(
            "SELECT id, type, payload, read_at, created_at FROM notifications.notifications"
            " WHERE user_id = :u AND in_app ORDER BY created_at DESC LIMIT :n"),
            {"u": current.user_id, "n": SHOWN}).all()
        return Inbox(unread=_unread(s, current.user_id), items=_views(s, list(rows)))


def _unread(s: Session, user_id: UUID) -> int:
    return int(s.execute(text("SELECT count(*) FROM notifications.notifications"
                              " WHERE user_id = :u AND read_at IS NULL AND in_app"),
                                {"u": user_id})
               .scalar_one())


def unread(current: CurrentSession) -> int:
    with tenant_session(_tenant(current)) as s:
        return _unread(s, current.user_id)


def mark_read(current: CurrentSession, body: ReadIn) -> None:
    with tenant_session(_tenant(current)) as s:
        s.execute(text("UPDATE notifications.notifications SET read_at = now()"
                       " WHERE user_id = :u AND read_at IS NULL"
                       " AND (:all OR id = ANY(:ids))"),
                  {"u": current.user_id, "all": body.all, "ids": body.ids})


# --- Preferences ---------------------------------------------------------------------------

def _defaults(s: Session) -> list[Choice]:
    rows = {r.type: r for r in s.execute(text(
        "SELECT type, in_app, email FROM notifications.tenant_defaults")).all()}
    return [Choice(type=t, in_app=rows[t].in_app, email=rows[t].email) if t in rows
            else Choice(type=t, in_app=True, email=t not in _EMAIL_OFF) for t in TYPES]


def preferences(current: CurrentSession) -> Preferences:
    with tenant_session(_tenant(current)) as s:
        base = {c.type: c for c in _defaults(s)}
        mine = {r.type: Choice(type=r.type, in_app=r.in_app, email=r.email) for r in s.execute(
            text("SELECT type, in_app, email FROM notifications.preferences WHERE user_id = :u"),
            {"u": current.user_id}).all()}
        digest = s.execute(text("SELECT email_digest FROM notifications.user_settings"
                                " WHERE user_id = :u"), {"u": current.user_id}).scalar()
        return Preferences(choices=[mine.get(t, base[t]) for t in TYPES],
                           email_digest=bool(digest),
                           defaults=list(base.values())
                           if identity.has_permission(current, "users.manage") else None)


def save_preferences(current: CurrentSession, body: PreferencesIn) -> Preferences:
    t = _tenant(current)
    with tenant_session(t) as s:
        for c in body.choices:
            s.execute(text(
                "INSERT INTO notifications.preferences (tenant_id, user_id, type, in_app, email)"
                " VALUES (:t, :u, :ty, :a, :e) ON CONFLICT (tenant_id, user_id, type)"
                " DO UPDATE SET in_app = EXCLUDED.in_app, email = EXCLUDED.email"),
                {"t": t, "u": current.user_id, "ty": c.type, "a": c.in_app, "e": c.email})
        s.execute(text(
            "INSERT INTO notifications.user_settings (tenant_id, user_id, email_digest)"
            " VALUES (:t, :u, :d) ON CONFLICT (tenant_id, user_id)"
            " DO UPDATE SET email_digest = EXCLUDED.email_digest"),
            {"t": t, "u": current.user_id, "d": body.email_digest})
    return preferences(current)


def save_defaults(current: CurrentSession, body: DefaultsIn) -> Preferences:
    """The workspace's defaults: for people who haven't chosen for themselves."""
    t = _tenant(current)
    if not identity.has_permission(current, "users.manage"):
        raise Forbidden
    with tenant_session(t) as s:
        for c in body.choices:
            s.execute(text(
                "INSERT INTO notifications.tenant_defaults (tenant_id, type, in_app, email)"
                " VALUES (:t, :ty, :a, :e) ON CONFLICT (tenant_id, type)"
                " DO UPDATE SET in_app = EXCLUDED.in_app, email = EXCLUDED.email"),
                {"t": t, "ty": c.type, "a": c.in_app, "e": c.email})
        identity.audit(s, current, "notifications.defaults_changed", "tenant", t, {})
    return preferences(current)


# --- Email ---------------------------------------------------------------------------------

_SUBJECT = {
    "run_finished": "Sourcing finished for {job}",
    "import_finished": "Your upload has finished",
    "candidate_moved": "{candidate} moved to {stage} in {job}",
    "sla_breached": "{candidate} is past the time limit in {stage} ({job})",
    "quota_80": "AI use is at 80% of today's limit",
    "quota_100": "AI use reached today's limit",
    "new_applicant": "New applicant for {job}: {candidate}",
    "candidate_clash": "{candidate}, in your job, was added to {job}",
    "candidate_replied": "{candidate} replied to your email",
    "portal_step": "{candidate} finished a step in their portal for {job}",
    "mention": "You were mentioned",
}


def _line(n: Notification) -> str:
    return _SUBJECT[n.type].format(job=n.job_title or "a job", stage=n.stage_name or "",
                                   candidate=n.candidate_name or "A candidate")


def send_emails(tenant_id: UUID, digest: bool) -> int:
    """Send waiting emails: each one now for people who want them as they happen, or one
    daily email for people who chose the digest. Returns how many emails went out."""
    sent = 0
    with tenant_session(tenant_id) as s:
        rows = s.execute(text(
            "SELECT n.id, n.user_id, n.type, n.payload, n.read_at, n.created_at"
            " FROM notifications.notifications n LEFT JOIN notifications.user_settings u"
            "  ON u.user_id = n.user_id WHERE n.email = 'pending'"
            "  AND coalesce(u.email_digest, false) = :d ORDER BY n.created_at"),
            {"d": digest}).all()
        if not rows:
            return 0
        views = dict(zip([r.id for r in rows], _views(s, list(rows)), strict=True))
        to = identity.emails(s, list({r.user_id for r in rows}))
        mine: dict[UUID, list[Notification]] = {}
        for r in rows:
            mine.setdefault(r.user_id, []).append(views[r.id])
        for user, items in mine.items():
            if user in to:
                lines = "\n".join(f"- {_line(n)}" for n in items)
                subject = (f"Your day: {len(items)} update{'s' if len(items) > 1 else ''}"
                           if digest or len(items) > 1
                           else _line(items[0]))
                try:
                    send_email(to[user], subject,
                               f"{lines}\n\nOpen them: {settings.web_url}/\n\n"
                               "Change what you get in Settings → Notifications.")
                except OSError:
                    log.warning("notification email failed; will retry")  # no address in logs
                    continue
                sent += 1
            s.execute(text("UPDATE notifications.notifications SET email = 'sent'"
                           " WHERE id = ANY(:ids)"), {"ids": [n.id for n in items]})
    return sent


# --- Privacy -------------------------------------------------------------------------------

def forget_candidate(s: Session, candidate_id: UUID) -> None:
    """Bell items about a person being deleted go with them."""
    s.execute(text("DELETE FROM notifications.notifications"
                   " WHERE payload->>'candidate_id' = :c"), {"c": str(candidate_id)})
