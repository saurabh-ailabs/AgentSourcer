"""Candidate communication (PRD §15): recruiters email candidates from their own mailbox,
using templates with merge fields, one at a time or as a sequence of timed steps. Replies are
read back from the mailbox; a reply stops the candidate's sequence and tells the sender.
The module's only entry point.

Before any email: the member may send (comms.send) and see contacts (contacts.view), the
candidate is in one of their jobs, has an email, isn't on the block list, and the workspace's
contact rule allows it (PRD §6.8). Workers run the same checks for sequence steps.

Only a preview of each email is kept; the mailbox holds the rest. Nothing is logged about
who was written to.
"""

import hashlib
import json
import logging
import secrets
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from redis import Redis
from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core import crypto, events, files
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.bank import service as bank
from app.modules.bank.schemas import CandidateIn
from app.modules.careers import service as careers
from app.modules.comms import providers
from app.modules.comms.providers import Event, Expired, Failed, Sent, Tokens
from app.modules.comms.schemas import (
    FIELD,
    Availability,
    AvailabilityIn,
    ConnectUrl,
    ContactRule,
    EmailContext,
    EmailDraft,
    EmailDraftIn,
    EmailIn,
    EmailTemplate,
    EmailTemplateIn,
    EnrollIn,
    Enrollment,
    Interview,
    InterviewBlock,
    InterviewContext,
    InterviewIn,
    InterviewOutcome,
    Mailbox,
    MailboxStatus,
    MeetingKind,
    Message,
    Person,
    PortalContext,
    PortalDetailsIn,
    PortalInvite,
    PortalInviteIn,
    PortalView,
    Provider,
    PublicAssessment,
    PublicBooked,
    PublicDetails,
    PublicInterview,
    PublicSlot,
    RecentContact,
    SendBlock,
    Sequence,
    SequenceIn,
    Step,
    StepIn,
)
from app.modules.compliance import service as compliance
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden, NotFound
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import CandidateEntry

log = logging.getLogger(__name__)
_redis = Redis.from_url(settings.redis_url)
PREVIEW = 500  # characters of each email kept for the timeline
# shortcut: replies are looked for in threads from the last 30 days, one API call per thread
# each run; switch to Gmail history / Graph delta queries when mailboxes hold many threads.
REPLY_WINDOW = timedelta(days=30)


def _tenant(current: CurrentSession, *permissions: str) -> UUID:
    if current.tenant_id is None or not all(identity.has_permission(current, p)
                                            for p in permissions):
        raise Forbidden
    return current.tenant_id


# --- Mailbox -------------------------------------------------------------------------------

_BOX = ("SELECT id, user_id, provider, email, tokens_encrypted, key_id, status, scopes"
        " FROM comms.mailbox_connections")


def _box(s: Session, user_id: UUID) -> Any:
    return s.execute(text(_BOX + " WHERE user_id = :u"), {"u": user_id}).first()


def mailbox(current: CurrentSession) -> MailboxStatus:
    with tenant_session(_tenant(current)) as s:
        r = _box(s, current.user_id)
    box = (Mailbox(provider=r.provider, email=r.email, status=r.status,
                   calendar=providers.has_calendar(r.provider, r.scopes))
           if r and r.status != "revoked" else None)
    return MailboxStatus(mailbox=box, providers=providers.available())


def _state_key(tenant_id: UUID, state: str) -> str:
    return f"t:{tenant_id}:oauth:{state}"


def connect_url(current: CurrentSession, provider: Provider) -> ConnectUrl:
    """Where to send the member to allow access to their mailbox. The state ties the
    callback to this member and expires in 10 minutes."""
    t = _tenant(current, "comms.send")
    if provider == "test" or provider not in providers.available():
        raise Conflict("provider_unavailable")
    state = secrets.token_urlsafe(24)
    _redis.set(_state_key(t, state), f"{current.user_id}:{provider}", ex=600)
    return ConnectUrl(url=providers.auth_url(provider, state))


def finish_connect(current: CurrentSession, provider: Provider, code: str, state: str) -> None:
    t = _tenant(current, "comms.send")
    if _redis.getdel(_state_key(t, state)) != f"{current.user_id}:{provider}".encode():
        raise Forbidden
    try:
        email, tokens = providers.exchange(provider, code)
    except (Expired, Failed) as e:
        raise Conflict("connect_failed") from e
    _save_box(current, t, provider, email, tokens)


def connect_test(current: CurrentSession) -> MailboxStatus:
    """Local development: a mailbox that delivers to Mailpit, as the member's own address."""
    t = _tenant(current, "comms.send")
    if "test" not in providers.available():
        raise Conflict("provider_unavailable")
    with tenant_session(t) as s:
        email = identity.emails(s, [current.user_id])[current.user_id].lower()
    _save_box(current, t, "test", email, None)
    return mailbox(current)


def _encrypt(tokens: Tokens) -> tuple[bytes, int]:
    return crypto.encrypt("mailbox_token", json.dumps(asdict(tokens)))


def _save_box(current: CurrentSession, t: UUID, provider: Provider, email: str,
              tokens: Tokens | None) -> None:
    blob, key_id = _encrypt(tokens) if tokens else (None, None)
    with tenant_session(t) as s:
        s.execute(text(
            "INSERT INTO comms.mailbox_connections (id, tenant_id, user_id, provider, email,"
            " tokens_encrypted, key_id, scopes) VALUES (:id, :t, :u, :p, :e, :b, :k, :sc)"
            " ON CONFLICT (tenant_id, user_id) DO UPDATE SET provider = EXCLUDED.provider,"
            " email = EXCLUDED.email, tokens_encrypted = EXCLUDED.tokens_encrypted,"
            " key_id = EXCLUDED.key_id, scopes = EXCLUDED.scopes, status = 'active',"
            " created_at = now()"),
            {"id": uuid7(), "t": t, "u": current.user_id, "p": provider, "e": email, "b": blob,
             "k": key_id, "sc": providers.SCOPES.get(provider, [])})
        identity.audit(s, current, "mailbox.connected", "tenant", t, {"provider": provider})


def disconnect(current: CurrentSession) -> MailboxStatus:
    """Forget the tokens; sequences sending from this mailbox stop.
    shortcut: the grant isn't revoked at Google or Microsoft (they can remove it there)."""
    t = _tenant(current)
    with tenant_session(t) as s:
        box = s.execute(text(
            "UPDATE comms.mailbox_connections SET status = 'revoked', tokens_encrypted = NULL,"
            " key_id = NULL WHERE user_id = :u AND status <> 'revoked' RETURNING id"),
            {"u": current.user_id}).scalar()
        if box:
            s.execute(text("UPDATE comms.sequence_enrollments SET status = 'stopped_manual',"
                           " next_send_at = NULL WHERE mailbox_id = :b AND status = 'active'"),
                      {"b": box})
            identity.audit(s, current, "mailbox.disconnected", "tenant", t)
    return mailbox(current)


def _tokens(s: Session, box: Any) -> Tokens | None:
    """Usable tokens, refreshed (and saved) when about to run out. Raises Expired."""
    if box.provider == "test":
        return None
    if box.tokens_encrypted is None:
        raise Expired
    tokens = Tokens(**json.loads(crypto.decrypt("mailbox_token", box.tokens_encrypted,
                                                box.key_id)))
    new = providers.fresh(box.provider, tokens)
    if new is None:
        return tokens
    blob, key_id = _encrypt(new)
    s.execute(text("UPDATE comms.mailbox_connections SET tokens_encrypted = :b, key_id = :k"
                   " WHERE id = :id"), {"b": blob, "k": key_id, "id": box.id})
    return new


def _expire(s: Session, box_id: UUID) -> None:
    s.execute(text("UPDATE comms.mailbox_connections SET status = 'expired' WHERE id = :id"),
              {"id": box_id})


# --- Templates -----------------------------------------------------------------------------

_TPL = ("SELECT id, name, subject, body, visibility, owner_id, updated_at"
        " FROM comms.email_templates WHERE (visibility = 'tenant' OR owner_id = :me)")


def _editable(current: CurrentSession, owner_id: UUID, shared: bool) -> bool:
    """Its owner; a shared one also by workspace admins."""
    return owner_id == current.user_id or (shared and identity.has_permission(current,
                                                                             "users.manage"))


def _templates(s: Session, current: CurrentSession, rows: list[Any]) -> list[EmailTemplate]:
    names = identity.names(s, list({r.owner_id for r in rows}))
    return [EmailTemplate(id=r.id, name=r.name, subject=r.subject, body=r.body,
                     visibility=r.visibility, owner_name=names.get(r.owner_id, ""),
                     can_edit=_editable(current, r.owner_id, r.visibility == "tenant"),
                     updated_at=r.updated_at) for r in rows]


def _template(s: Session, current: CurrentSession, template_id: UUID) -> Any:
    r = s.execute(text(_TPL + " AND id = :id"), {"me": current.user_id, "id": template_id}).first()
    if r is None:
        raise NotFound
    return r


def templates(current: CurrentSession) -> list[EmailTemplate]:
    """Shared ones and the member's own."""
    with tenant_session(_tenant(current, "comms.send")) as s:
        rows = s.execute(text(_TPL + " ORDER BY lower(name)"), {"me": current.user_id}).all()
        return _templates(s, current, list(rows))


def create_template(current: CurrentSession, body: EmailTemplateIn) -> EmailTemplate:
    with tenant_session(_tenant(current, "comms.send")) as s:
        tid = uuid7()
        s.execute(text("INSERT INTO comms.email_templates (id, tenant_id, name, subject, body,"
                       " visibility, owner_id) VALUES (:id, core.current_tenant_id(), :n, :s,"
                       " :b, :v, :u)"),
                  {"id": tid, "n": body.name, "s": body.subject, "b": body.body,
                   "v": body.visibility, "u": current.user_id})
        identity.audit(s, current, "email_template.created", "email_template", tid)
        return _templates(s, current, [_template(s, current, tid)])[0]


def _used(s: Session, template_id: UUID) -> bool:
    return bool(s.execute(text("SELECT EXISTS (SELECT 1 FROM comms.sequence_steps"
                               " WHERE template_id = :t)"), {"t": template_id}).scalar())


def update_template(current: CurrentSession, template_id: UUID,
                    body: EmailTemplateIn) -> EmailTemplate:
    with tenant_session(_tenant(current, "comms.send")) as s:
        r = _template(s, current, template_id)
        if not _editable(current, r.owner_id, r.visibility == "tenant"):
            raise Forbidden
        if body.visibility == "private" and _used(s, template_id):
            raise Conflict("in_use")  # sequences are shared, so their steps must be too
        s.execute(text("UPDATE comms.email_templates SET name = :n, subject = :s, body = :b,"
                       " visibility = :v, updated_at = now() WHERE id = :id"),
                  {"id": template_id, "n": body.name, "s": body.subject, "b": body.body,
                   "v": body.visibility})
        identity.audit(s, current, "email_template.updated", "email_template", template_id)
        return _templates(s, current, [_template(s, current, template_id)])[0]


def delete_template(current: CurrentSession, template_id: UUID) -> None:
    with tenant_session(_tenant(current, "comms.send")) as s:
        r = _template(s, current, template_id)
        if not _editable(current, r.owner_id, r.visibility == "tenant"):
            raise Forbidden
        if _used(s, template_id):
            raise Conflict("in_use")
        s.execute(text("DELETE FROM comms.email_templates WHERE id = :id"), {"id": template_id})
        identity.audit(s, current, "email_template.deleted", "email_template", template_id)


# --- Sequences (shared across the workspace) ------------------------------------------------

def _sequences(s: Session, current: CurrentSession, only: UUID | None = None) -> list[Sequence]:
    rows = s.execute(text(
        "SELECT q.id, q.name, q.active, q.owner_id, (SELECT count(*) FROM"
        " comms.sequence_enrollments e WHERE e.sequence_id = q.id AND e.status = 'active')"
        " AS running FROM comms.sequences q WHERE (CAST(:id AS uuid) IS NULL OR q.id = :id)"
        " ORDER BY lower(q.name)"), {"id": only}).all()
    if only and not rows:
        raise NotFound
    steps: dict[UUID, list[Step]] = {}
    for r in s.execute(text(
            "SELECT st.sequence_id, st.position, st.delay_days, st.template_id, t.name"
            " FROM comms.sequence_steps st JOIN comms.email_templates t ON t.id = st.template_id"
            " WHERE st.sequence_id = ANY(:ids) ORDER BY st.position"),
            {"ids": [r.id for r in rows]}):
        steps.setdefault(r.sequence_id, []).append(Step(
            template_id=r.template_id, delay_days=r.delay_days, position=r.position,
            template_name=r.name))
    names = identity.names(s, list({r.owner_id for r in rows}))
    return [Sequence(id=r.id, name=r.name, active=r.active, owner_name=names.get(r.owner_id, ""),
                     can_edit=_editable(current, r.owner_id, True), steps=steps.get(r.id, []),
                     running=r.running) for r in rows]


def sequences(current: CurrentSession) -> list[Sequence]:
    with tenant_session(_tenant(current, "comms.send")) as s:
        return _sequences(s, current)


def _write_steps(s: Session, sequence_id: UUID, steps: list[StepIn]) -> None:
    ids = {st.template_id for st in steps}
    shared = set(s.execute(text("SELECT id FROM comms.email_templates WHERE id = ANY(:ids)"
                                " AND visibility = 'tenant'"), {"ids": list(ids)}).scalars())
    if ids - shared:
        raise Conflict("template_not_shared")
    s.execute(text("DELETE FROM comms.sequence_steps WHERE sequence_id = :q"), {"q": sequence_id})
    for i, st in enumerate(steps, 1):
        s.execute(text("INSERT INTO comms.sequence_steps (id, tenant_id, sequence_id, position,"
                       " delay_days, template_id) VALUES (:id, core.current_tenant_id(), :q, :p,"
                       " :d, :t)"),
                  {"id": uuid7(), "q": sequence_id, "p": i, "d": st.delay_days,
                   "t": st.template_id})


def create_sequence(current: CurrentSession, body: SequenceIn) -> Sequence:
    with tenant_session(_tenant(current, "comms.send")) as s:
        qid = uuid7()
        s.execute(text("INSERT INTO comms.sequences (id, tenant_id, name, owner_id, active)"
                       " VALUES (:id, core.current_tenant_id(), :n, :u, :a)"),
                  {"id": qid, "n": body.name, "u": current.user_id, "a": body.active})
        _write_steps(s, qid, body.steps)
        identity.audit(s, current, "sequence.created", "sequence", qid)
        return _sequences(s, current, qid)[0]


def _editable_sequence(s: Session, current: CurrentSession, sequence_id: UUID) -> None:
    q = _sequences(s, current, sequence_id)[0]
    if not q.can_edit:
        raise Forbidden


def update_sequence(current: CurrentSession, sequence_id: UUID, body: SequenceIn) -> Sequence:
    """Candidates already in it carry on from their next step number. Turning it off pauses
    their next emails."""
    with tenant_session(_tenant(current, "comms.send")) as s:
        _editable_sequence(s, current, sequence_id)
        s.execute(text("UPDATE comms.sequences SET name = :n, active = :a WHERE id = :id"),
                  {"id": sequence_id, "n": body.name, "a": body.active})
        _write_steps(s, sequence_id, body.steps)
        identity.audit(s, current, "sequence.updated", "sequence", sequence_id)
        return _sequences(s, current, sequence_id)[0]


def delete_sequence(current: CurrentSession, sequence_id: UUID) -> None:
    with tenant_session(_tenant(current, "comms.send")) as s:
        _editable_sequence(s, current, sequence_id)
        if s.execute(text("SELECT EXISTS (SELECT 1 FROM comms.sequence_enrollments"
                          " WHERE sequence_id = :q)"), {"q": sequence_id}).scalar():
            raise Conflict("in_use")  # turn it off instead; its history stays
        s.execute(text("DELETE FROM comms.sequences WHERE id = :id"), {"id": sequence_id})
        identity.audit(s, current, "sequence.deleted", "sequence", sequence_id)


# --- Writing to a candidate ----------------------------------------------------------------

def _visible(s: Session, current: CurrentSession, candidate_id: UUID) -> list[CandidateEntry]:
    """The candidate's jobs the member sees; 404 unless they may see the candidate at all."""
    owner = bank.owner_of(s, candidate_id)
    entries = workspace.candidate_entries(s, current, candidate_id)
    if not entries and owner != current.user_id and identity.access(current).scope != "tenant":
        raise NotFound
    return entries


def _check_job(entries: list[CandidateEntry], job_id: UUID | None) -> None:
    if job_id and job_id not in {e.job_id for e in entries}:
        raise NotFound


def _recent(s: Session, candidate_id: UUID) -> Any:
    return s.execute(text(
        "SELECT sent_by, sent_at FROM comms.messages WHERE candidate_id = :c"
        " AND direction = 'outbound' AND status = 'sent' ORDER BY sent_at DESC LIMIT 1"),
        {"c": candidate_id}).first()


def _reason(s: Session, user_id: UUID, candidate_id: UUID, in_pipeline: bool,
            box: Any) -> tuple[SendBlock | None, str]:
    """Why an email from this member can't go now (else None), and the address."""
    if not in_pipeline:
        return "not_in_pipeline", ""
    if box is None or box.status == "revoked":
        return "no_mailbox", ""
    if box.status == "expired":
        return "mailbox_expired", ""
    address = bank.primary_contacts(s, [candidate_id]).get(candidate_id, {}).get("email")
    if not address:
        return "no_email", ""
    if compliance.is_blocked(s, "email", address):
        return "suppressed", ""
    rule, days = identity.contact_rule(s)
    last = _recent(s, candidate_id)
    if (rule == "block" and last and last.sent_by != user_id
            and last.sent_at > datetime.now(UTC) - timedelta(days=days)
            and bank.owner_of(s, candidate_id) != user_id):
        # shortcut: the owner writes to them themselves; no "ask the owner" approval yet.
        return "recently_contacted", ""
    return None, address


def _messages(s: Session, candidate_id: UUID) -> list[Message]:
    rows = s.execute(text(
        "SELECT m.id, m.direction, m.status, m.subject, m.body_preview,"
        " coalesce(m.sent_at, m.created_at) AS at, m.sent_by, m.job_id, q.name AS sequence_name"
        " FROM comms.messages m LEFT JOIN comms.sequence_enrollments e ON e.id = m.enrollment_id"
        " LEFT JOIN comms.sequences q ON q.id = e.sequence_id WHERE m.candidate_id = :c"
        " ORDER BY at DESC LIMIT 100"), {"c": candidate_id}).all()
    names = identity.names(s, list({r.sent_by for r in rows if r.sent_by}))
    jobs = {j.id: j.title for j in workspace.job_basics(s, list({r.job_id for r in rows
                                                                 if r.job_id}))}
    return [Message(id=r.id, direction=r.direction, status=r.status, subject=r.subject,
                    body_preview=r.body_preview, at=r.at,
                    sender_name=names.get(r.sent_by) if r.sent_by else None, job_id=r.job_id,
                    job_title=jobs.get(r.job_id) if r.job_id else None,
                    sequence_name=r.sequence_name) for r in rows]


def _enrollments(s: Session, candidate_id: UUID | None = None,
                 only: UUID | None = None) -> list[Enrollment]:
    rows = s.execute(text(
        "SELECT e.id, e.sequence_id, q.name, e.status, e.next_step_position, e.next_send_at,"
        " e.enrolled_by, e.job_id, e.created_at, (SELECT count(*) FROM comms.sequence_steps st"
        " WHERE st.sequence_id = e.sequence_id) AS steps FROM comms.sequence_enrollments e"
        " JOIN comms.sequences q ON q.id = e.sequence_id"
        " WHERE (CAST(:c AS uuid) IS NULL OR e.candidate_id = :c)"
        " AND (CAST(:id AS uuid) IS NULL OR e.id = :id) ORDER BY e.created_at DESC"),
        {"c": candidate_id, "id": only}).all()
    names = identity.names(s, list({r.enrolled_by for r in rows}))
    jobs = {j.id: j.title for j in workspace.job_basics(s, list({r.job_id for r in rows
                                                                 if r.job_id}))}
    return [Enrollment(id=r.id, sequence_id=r.sequence_id, sequence_name=r.name, status=r.status,
                       next_step_position=r.next_step_position, steps=r.steps,
                       next_send_at=r.next_send_at, enrolled_by_name=names.get(r.enrolled_by, ""),
                       job_title=jobs.get(r.job_id) if r.job_id else None,
                       created_at=r.created_at) for r in rows]


def email_context(current: CurrentSession, candidate_id: UUID) -> EmailContext:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        entries = _visible(s, current, candidate_id)
        reason: SendBlock | None
        if not (identity.has_permission(current, "comms.send")
                and identity.has_permission(current, "contacts.view")):
            reason = "no_permission"
        else:
            reason, _ = _reason(s, current.user_id, candidate_id, bool(entries),
                                _box(s, current.user_id))
        rule, days = identity.contact_rule(s)
        last = _recent(s, candidate_id)
        recent = None
        if last:
            recent = RecentContact(by_name=identity.names(s, [last.sent_by]).get(last.sent_by, ""),
                                   at=last.sent_at, mine=last.sent_by == current.user_id)
        return EmailContext(messages=_messages(s, candidate_id),
                            enrollments=_enrollments(s, candidate_id), can_send=reason is None,
                            reason=reason, recent=recent, rule=rule,  # type: ignore[arg-type]
                            block_days=days)


def _values(s: Session, candidate_id: UUID, job_id: UUID | None, sender: UUID) -> dict[str, str]:
    name = bank.cards(s, [candidate_id])[candidate_id].full_name
    job = workspace.job_basics(s, [job_id])[0].title if job_id else ""
    return {"first_name": (name.split() or [""])[0], "full_name": name, "job_title": job,
            "company_name": identity.tenant_name(s),
            "sender_name": identity.names(s, [sender]).get(sender, "")}


def _render(template: str, values: dict[str, str]) -> str:
    return FIELD.sub(lambda m: values.get(m.group(1), ""), template)


def draft(current: CurrentSession, candidate_id: UUID, body: EmailDraftIn) -> EmailDraft:
    """A template filled in for this candidate, to edit before sending."""
    with tenant_session(_tenant(current, "comms.send")) as s:
        entries = _visible(s, current, candidate_id)
        _check_job(entries, body.job_id)
        t = _template(s, current, body.template_id)
        values = _values(s, candidate_id, body.job_id, current.user_id)
        return EmailDraft(subject=_render(t.subject, values), body=_render(t.body, values))


def _record(s: Session, candidate_id: UUID, job_id: UUID | None, box: Any, sent_by: UUID,
            sent: Sent, subject: str, body: str, enrollment_id: UUID | None = None) -> UUID:
    mid = uuid7()
    s.execute(text(
        "INSERT INTO comms.messages (id, tenant_id, candidate_id, job_id, mailbox_id,"
        " enrollment_id, sent_by, direction, provider_message_id, thread_id, subject,"
        " body_preview, status, sent_at) VALUES (:id, core.current_tenant_id(), :c, :j, :b, :e,"
        " :u, 'outbound', :pm, :th, :s, :p, 'sent', now())"),
        {"id": mid, "c": candidate_id, "j": job_id, "b": box.id, "e": enrollment_id,
         "u": sent_by, "pm": sent.message_id, "th": sent.thread_id, "s": subject,
         "p": body[:PREVIEW]})
    bank.mark_contacted(s, candidate_id)
    return mid


def send(current: CurrentSession, candidate_id: UUID, body: EmailIn) -> Message:
    """Sent now, from the member's mailbox. 409 with the reason when it can't go."""
    problem: str | None = None
    with tenant_session(_tenant(current, "comms.send", "contacts.view")) as s:
        entries = _visible(s, current, candidate_id)
        _check_job(entries, body.job_id)
        box = _box(s, current.user_id)
        reason, address = _reason(s, current.user_id, candidate_id, bool(entries), box)
        if reason:
            raise Conflict(reason)
        values = _values(s, candidate_id, body.job_id, current.user_id)
        subject, text_ = _render(body.subject, values), _render(body.body, values)
        try:
            sent = providers.send(box.provider, _tokens(s, box), box.email, address, subject,
                                  text_)
        except Expired:
            _expire(s, box.id)
            problem = "mailbox_expired"
        except Failed:
            problem = "send_failed"
        if problem is None:
            mid = _record(s, candidate_id, body.job_id, box, current.user_id, sent, subject,
                          text_)
            identity.audit(s, current, "email.sent", "candidate", candidate_id,
                           {"provider": box.provider})
            return next(m for m in _messages(s, candidate_id) if m.id == mid)
    raise Conflict(problem)  # outside the transaction, so an expired mailbox is saved as such


def enroll(current: CurrentSession, candidate_id: UUID, body: EnrollIn) -> Enrollment:
    """The first step goes out after its delay (0 days: within a minute)."""
    with tenant_session(_tenant(current, "comms.send", "contacts.view")) as s:
        entries = _visible(s, current, candidate_id)
        _check_job(entries, body.job_id)
        box = _box(s, current.user_id)
        reason, _ = _reason(s, current.user_id, candidate_id, bool(entries), box)
        if reason:
            raise Conflict(reason)
        q = _sequences(s, current, body.sequence_id)[0]
        if not q.active or not q.steps:
            raise Conflict("sequence_inactive")
        if body.job_id is None and any("job_title" in FIELD.findall(f"{t.subject} {t.body}")
                                       for t in s.execute(text(
                                           "SELECT subject, body FROM comms.email_templates"
                                           " WHERE id = ANY(:ids)"),
                                           {"ids": [st.template_id for st in q.steps]})):
            raise Conflict("needs_job")
        if s.execute(text("SELECT EXISTS (SELECT 1 FROM comms.sequence_enrollments"
                          " WHERE candidate_id = :c AND status = 'active')"),
                     {"c": candidate_id}).scalar():
            raise Conflict("already_enrolled")
        eid = uuid7()
        s.execute(text(
            "INSERT INTO comms.sequence_enrollments (id, tenant_id, sequence_id, candidate_id,"
            " job_id, mailbox_id, next_step_position, next_send_at, enrolled_by) VALUES (:id,"
            " core.current_tenant_id(), :q, :c, :j, :b, 1, now() + make_interval(days => :d),"
            " :u)"),
            {"id": eid, "q": q.id, "c": candidate_id, "j": body.job_id, "b": box.id,
             "d": q.steps[0].delay_days, "u": current.user_id})
        identity.audit(s, current, "sequence.enrolled", "candidate", candidate_id,
                       {"sequence_id": str(q.id)})
        return _enrollments(s, only=eid)[0]


def stop(current: CurrentSession, enrollment_id: UUID) -> Enrollment:
    with tenant_session(_tenant(current, "comms.send")) as s:
        cid = s.execute(text("SELECT candidate_id FROM comms.sequence_enrollments WHERE id = :id"),
                        {"id": enrollment_id}).scalar()
        if cid is None:
            raise NotFound
        _visible(s, current, cid)
        s.execute(text("UPDATE comms.sequence_enrollments SET status = 'stopped_manual',"
                       " next_send_at = NULL WHERE id = :id AND status = 'active'"),
                  {"id": enrollment_id})
        identity.audit(s, current, "sequence.stopped", "candidate", cid)
        return _enrollments(s, only=enrollment_id)[0]


def contact_rule(current: CurrentSession) -> ContactRule:
    with tenant_session(_tenant(current)) as s:
        rule, days = identity.contact_rule(s)
    return ContactRule(rule=rule, days=days)  # type: ignore[arg-type]


def set_contact_rule(current: CurrentSession, body: ContactRule) -> ContactRule:
    identity.set_contact_rule(current, body.rule, body.days)
    return contact_rule(current)


# --- Interviews (PRD §15 calendar) ----------------------------------------------------------
# Booked on the organiser's calendar through their connected mailbox; the calendar sends the
# invitations. Only the organiser moves, cancels or closes one, since it sits in their calendar.

_IV = ("SELECT id, candidate_id, job_id, mailbox_id, organizer_id, title, starts_at, ends_at,"
       " interviewer_ids, invite_candidate, meeting, location_or_link, notes, calendar_event_id,"
       " status FROM comms.interviews")
VIDEO = ("google_meet", "teams")


def _interviews(s: Session, me: UUID | None, rows: list[Any]) -> list[Interview]:
    names = identity.names(s, list({u for r in rows for u in [r.organizer_id,
                                                               *r.interviewer_ids]}))
    jobs = {j.id: j.title for j in workspace.job_basics(s, list({r.job_id for r in rows}))}
    return [Interview(
        id=r.id, job_id=r.job_id, job_title=jobs.get(r.job_id, ""), title=r.title,
        starts_at=r.starts_at, ends_at=r.ends_at,
        interviewers=[Person(id=u, name=names.get(u, "")) for u in r.interviewer_ids],
        organizer_name=names.get(r.organizer_id, ""), meeting=r.meeting,
        location_or_link=r.location_or_link, notes=r.notes or "",
        invite_candidate=r.invite_candidate, status=r.status,
        on_calendar=r.calendar_event_id is not None,
        can_edit=r.organizer_id == me) for r in rows]


def _interview_reason(current: CurrentSession, entries: list[CandidateEntry],
                      box: Any) -> InterviewBlock | None:
    if not (identity.has_permission(current, "comms.send")
            and identity.has_permission(current, "contacts.view")):
        return "no_permission"
    if not entries:
        return "not_in_pipeline"
    if box is None or box.status == "revoked":
        return "no_mailbox"
    if box.status == "expired":
        return "mailbox_expired"
    if not providers.has_calendar(box.provider, box.scopes):
        return "no_calendar"
    return None


def _candidate_address(s: Session, candidate_id: UUID) -> str | None:
    """Their email, unless they're on the block list."""
    address = bank.primary_contacts(s, [candidate_id]).get(candidate_id, {}).get("email")
    return address if address and not compliance.is_blocked(s, "email", address) else None


def interview_context(current: CurrentSession, candidate_id: UUID) -> InterviewContext:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        entries = _visible(s, current, candidate_id)
        box = _box(s, current.user_id)
        reason = _interview_reason(current, entries, box)
        rows = s.execute(text(_IV + " WHERE candidate_id = :c ORDER BY starts_at DESC LIMIT 100"),
                         {"c": candidate_id}).all()
        meetings: list[MeetingKind] = []
        if reason is None:
            meetings = [*providers.video(box.provider), "link", "in_person",  # type: ignore[list-item]
                        "phone"]
        return InterviewContext(
            interviews=_interviews(s, current.user_id, list(rows)), can_schedule=reason is None,
            reason=reason, meetings=meetings,
            candidate_email=reason is None and _candidate_address(s, candidate_id) is not None)


def _event(s: Session, candidate_id: UUID, body: InterviewIn, organizer: str) -> Event:
    """The calendar event: interviewers (active members) and, if asked, the candidate."""
    people = identity.emails(s, body.interviewer_ids)
    if len(people) != len(set(body.interviewer_ids)):
        raise Conflict("unknown_interviewer")
    attendees = [e.lower() for e in people.values()]
    if body.invite_candidate:
        address = _candidate_address(s, candidate_id)
        if not address:
            raise Conflict("no_email")
        attendees.append(address.lower())
    where = None if body.meeting in VIDEO else (body.location or "").strip() or None
    end = body.starts_at + timedelta(minutes=body.duration_minutes)
    return Event(title=body.title, description=body.notes, start=body.starts_at, end=end,
                 attendees=sorted(set(attendees) - {organizer.lower()}), meeting=body.meeting,
                 location=where)


def _book(s: Session, organizer_id: UUID, box: Any, candidate_id: UUID, entry_id: UUID,
          body: InterviewIn) -> UUID:
    """On the organiser's calendar, then saved. Raises Expired or Failed from the calendar."""
    ev = _event(s, candidate_id, body, box.email)
    booked = providers.book(box.provider, _tokens(s, box), box.email, ev)
    iid = uuid7()
    s.execute(text(
        "INSERT INTO comms.interviews (id, tenant_id, candidate_id, job_id, pipeline_entry_id,"
        " mailbox_id, organizer_id, title, starts_at, ends_at, interviewer_ids,"
        " invite_candidate, meeting, location_or_link, notes, calendar_event_id) VALUES (:id,"
        " core.current_tenant_id(), :c, :j, :pe, :b, :u, :t, :st, :en, :iv, :ic, :m, :loc, :n,"
        " :ev)"),
        {"id": iid, "c": candidate_id, "j": body.job_id, "pe": entry_id, "b": box.id,
         "u": organizer_id, "t": body.title, "st": ev.start, "en": ev.end,
         "iv": list(dict.fromkeys(body.interviewer_ids)), "ic": body.invite_candidate,
         "m": body.meeting, "loc": booked.join_url or ev.location, "n": body.notes,
         "ev": booked.event_id})
    return iid


def schedule(current: CurrentSession, candidate_id: UUID, body: InterviewIn) -> Interview:
    """Books it on the member's calendar. 409 with why it can't: no_mailbox, mailbox_expired,
    no_calendar, meeting_unavailable, unknown_interviewer, no_email, calendar_failed."""
    problem: str | None = None
    with tenant_session(_tenant(current, "comms.send", "contacts.view")) as s:
        entries = _visible(s, current, candidate_id)
        entry = next((e for e in entries if e.job_id == body.job_id), None)
        if entry is None:
            raise NotFound
        box = _box(s, current.user_id)
        reason = _interview_reason(current, entries, box)
        if reason:
            raise Conflict(reason)
        if body.meeting in VIDEO and body.meeting not in providers.video(box.provider):
            raise Conflict("meeting_unavailable")  # Meet needs Google, Teams needs Microsoft
        try:
            iid = _book(s, current.user_id, box, candidate_id, entry.id, body)
        except Expired:
            _expire(s, box.id)
            problem = "mailbox_expired"
        except Failed:
            problem = "calendar_failed"
        if problem is None:
            identity.audit(s, current, "interview.scheduled", "candidate", candidate_id,
                           {"meeting": body.meeting})
            return _interviews(s, current.user_id, [s.execute(text(_IV + " WHERE id = :id"),
                                                      {"id": iid}).one()])[0]
    raise Conflict(problem)  # outside the transaction, so an expired mailbox is saved as such


def _mine(s: Session, current: CurrentSession, interview_id: UUID) -> tuple[Any, Any]:
    """The interview (locked) and its mailbox; only its organiser, while it's scheduled."""
    r = s.execute(text(_IV + " WHERE id = :id FOR UPDATE"), {"id": interview_id}).first()
    if r is None:
        raise NotFound
    _visible(s, current, r.candidate_id)
    if r.organizer_id != current.user_id:
        raise Forbidden
    box = (s.execute(text(_BOX + " WHERE id = :id"), {"id": r.mailbox_id}).first()
           if r.mailbox_id else None)
    return r, box


def reschedule(current: CurrentSession, interview_id: UUID, body: InterviewIn) -> Interview:
    """New time, interviewers or details; the job and kind of meeting stay (cancel and book
    again to change them). Everyone invited gets the update."""
    problem: str | None = None
    with tenant_session(_tenant(current, "comms.send", "contacts.view")) as s:
        r, box = _mine(s, current, interview_id)
        if r.status != "scheduled":
            raise Conflict("not_scheduled")
        if box is None or box.status != "active":
            raise Conflict("mailbox_expired" if box and box.status == "expired" else "no_mailbox")
        body = body.model_copy(update={"job_id": r.job_id, "meeting": r.meeting})
        ev = _event(s, r.candidate_id, body, box.email)
        join = r.location_or_link if r.meeting in VIDEO else None
        try:
            if r.calendar_event_id:
                providers.rebook(box.provider, _tokens(s, box), box.email, r.calendar_event_id,
                                 ev, join)
        except Expired:
            _expire(s, box.id)
            problem = "mailbox_expired"
        except Failed:
            problem = "calendar_failed"
        if problem is None:
            s.execute(text(
                "UPDATE comms.interviews SET title = :t, starts_at = :st, ends_at = :en,"
                " interviewer_ids = :iv, invite_candidate = :ic, location_or_link = :loc,"
                " notes = :n, updated_at = now() WHERE id = :id"),
                {"id": r.id, "t": body.title, "st": ev.start, "en": ev.end,
                 "iv": list(dict.fromkeys(body.interviewer_ids)), "ic": body.invite_candidate,
                 "loc": join or ev.location, "n": body.notes})
            identity.audit(s, current, "interview.rescheduled", "candidate", r.candidate_id)
            return _interviews(s, current.user_id, [s.execute(text(_IV + " WHERE id = :id"),
                                                      {"id": r.id}).one()])[0]
    raise Conflict(problem)


def cancel_interview(current: CurrentSession, interview_id: UUID) -> Interview:
    """Removed from the calendar, which tells everyone invited. If the mailbox is no longer
    connected it is cancelled here only (it can't be reached)."""
    with tenant_session(_tenant(current, "comms.send")) as s:
        r, box = _mine(s, current, interview_id)
        if r.status != "scheduled":
            raise Conflict("not_scheduled")
        if box is not None and box.status == "active" and r.calendar_event_id:
            ev = Event(title=r.title, description=r.notes or "", start=r.starts_at,
                       end=r.ends_at, attendees=[], meeting=r.meeting, location=None)
            try:
                providers.cancel(box.provider, _tokens(s, box), box.email,
                                 r.calendar_event_id, ev)
            except Expired:
                pass  # can't reach the calendar any more; cancel it here
            except Failed as e:
                raise Conflict("calendar_failed") from e
        s.execute(text("UPDATE comms.interviews SET status = 'cancelled', updated_at = now()"
                       " WHERE id = :id"), {"id": r.id})
        identity.audit(s, current, "interview.cancelled", "candidate", r.candidate_id)
        return _interviews(s, current.user_id, [s.execute(text(_IV + " WHERE id = :id"),
                                                  {"id": r.id}).one()])[0]


def interview_outcome(current: CurrentSession, interview_id: UUID,
                      body: InterviewOutcome) -> Interview:
    """It happened, or the candidate didn't come. Moving them on is still the recruiter's
    own step on the job board."""
    with tenant_session(_tenant(current, "comms.send")) as s:
        r, _ = _mine(s, current, interview_id)
        if r.status == "cancelled":
            raise Conflict("not_scheduled")
        s.execute(text("UPDATE comms.interviews SET status = :st, updated_at = now()"
                       " WHERE id = :id"), {"id": r.id, "st": body.status})
        identity.audit(s, current, "interview.closed", "candidate", r.candidate_id,
                       {"status": body.status})
        return _interviews(s, current.user_id, [s.execute(text(_IV + " WHERE id = :id"),
                                                  {"id": r.id}).one()])[0]


def availability(current: CurrentSession, candidate_id: UUID,
                 body: AvailabilityIn) -> Availability:
    """Interviewers who are taken then: another interview booked here, or (when the
    member's calendar can see theirs, usually same company) busy on their calendar."""
    start = body.starts_at
    end = start + timedelta(minutes=body.duration_minutes)
    wanted = list(dict.fromkeys(body.interviewer_ids))
    with tenant_session(_tenant(current, "comms.send")) as s:
        _visible(s, current, candidate_id)
        taken: set[UUID] = set()
        for r in s.execute(text(
                "SELECT organizer_id, interviewer_ids FROM comms.interviews"
                " WHERE status = 'scheduled' AND starts_at < :en AND ends_at > :st"
                " AND (CAST(:x AS uuid) IS NULL OR id <> :x)"),
                {"st": start, "en": end, "x": body.exclude}):
            taken |= set(r.interviewer_ids)
        busy_ids = taken & set(wanted)
        checked = False
        box = _box(s, current.user_id)
        if box is not None and box.status == "active" and providers.has_calendar(box.provider,
                                                                                  box.scopes):
            emails = identity.emails(s, wanted)
            try:
                found = providers.busy(box.provider, _tokens(s, box), list(emails.values()),
                                       start, end)
            except (Expired, Failed):
                found = None
            if found is not None:
                checked = True
                busy_ids |= {u for u, e in emails.items() if e.lower() in found}
    return Availability(busy=[u for u in wanted if u in busy_ids], calendar_checked=checked)


# --- Candidate portal (PRD §15) -------------------------------------------------------------
# A recruiter emails a private link (from their mailbox, like any email). The candidate, with
# no account, confirms their details, opens an assessment elsewhere and says they've finished,
# and picks one of the offered times, which books on the recruiter's calendar. Each step tells
# the recruiter; once all are done the candidate's status moves on inside the current stage
# (in progress when an interview was booked, else completed). The stage is the recruiter's.

PORTAL_DAYS = 14  # shortcut: fixed expiry; make it a workspace setting if anyone asks
PORTAL_IP_PER_HOUR = 60
_PI = "SELECT * FROM comms.portal_invites"


def _portal_state(r: Any) -> str:
    if r.revoked_at:
        return "revoked"
    if r.completed_at:
        return "completed"
    return "expired" if r.expires_at <= datetime.now(UTC) else "open"


def _portal_invites(s: Session, rows: list[Any]) -> list[PortalInvite]:
    ids = [r.id for r in rows]
    slots: dict[UUID, list[datetime]] = {}
    for x in s.execute(text("SELECT invite_id, starts_at FROM comms.portal_slots"
                            " WHERE invite_id = ANY(:ids) ORDER BY starts_at"), {"ids": ids}):
        slots.setdefault(x.invite_id, []).append(x.starts_at)
    picked: dict[UUID, datetime] = dict(s.execute(text(
        "SELECT id, starts_at FROM comms.interviews WHERE id = ANY(:ids)"),
        {"ids": [r.interview_id for r in rows if r.interview_id]}).all())
    names = identity.names(s, list({r.created_by for r in rows}))
    jobs = {j.id: j.title for j in workspace.job_basics(s, list({r.job_id for r in rows}))}
    return [PortalInvite(
        id=r.id, job_id=r.job_id, job_title=jobs.get(r.job_id, ""),
        sent_by_name=names.get(r.created_by, ""), created_at=r.created_at,
        expires_at=r.expires_at, state=_portal_state(r),  # type: ignore[arg-type]
        opened_at=r.opened_at, ask_details=r.ask_details, details_at=r.details_at,
        consent_version=r.consent_version, assessment_name=r.assessment_name,
        assessment_url=r.assessment_url,
        assessment_at=r.assessment_at, slot_times=slots.get(r.id, []),
        slot_minutes=r.slot_minutes, interview_id=r.interview_id,
        picked_at=picked.get(r.interview_id), can_revoke=_portal_state(r) == "open")
        for r in rows]


def portal_context(current: CurrentSession, candidate_id: UUID) -> PortalContext:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        entries = _visible(s, current, candidate_id)
        box = _box(s, current.user_id)
        reason: SendBlock | None
        if not (identity.has_permission(current, "comms.send")
                and identity.has_permission(current, "contacts.view")):
            reason = "no_permission"
        else:
            reason, _ = _reason(s, current.user_id, candidate_id, bool(entries), box)
        meetings: list[MeetingKind] = []
        if reason is None and providers.has_calendar(box.provider, box.scopes):
            meetings = [*providers.video(box.provider), "link", "in_person",  # type: ignore[list-item]
                        "phone"]
        rows = s.execute(text(_PI + " WHERE candidate_id = :c ORDER BY created_at DESC LIMIT 20"),
                         {"c": candidate_id}).all()
        return PortalContext(invites=_portal_invites(s, list(rows)),
                             can_invite=reason is None, reason=reason, meetings=meetings)


def _portal_email(s: Session, candidate_id: UUID, job_title: str, sender: UUID,
                  body: PortalInviteIn, link: str, until: datetime) -> tuple[str, str]:
    """The invitation email: subject and text. The link is the candidate's key."""
    company = identity.tenant_name(s)
    first = (bank.cards(s, [candidate_id])[candidate_id].full_name.split() or [""])[0]
    steps = (["- confirm your details"] if body.ask_details else []) \
        + ([f"- complete the {body.assessment_name or 'assessment'}"] if body.assessment_url
           else []) + (["- pick a time for your interview"] if body.slots else [])
    text_ = "\n".join([
        f"Hi {first},", "", *([body.message.strip(), ""] if body.message.strip() else []),
        f"For the {job_title} role at {company}, the next steps are:", *steps, "",
        f"Open your page: {link}",
        f"It works until {until:%d %B %Y} and is just for you, so please don't forward it.", "",
        identity.names(s, [sender]).get(sender, "")])
    return f"Next steps for {job_title} at {company}", text_


def send_portal_invite(current: CurrentSession, candidate_id: UUID,
                       body: PortalInviteIn) -> PortalInvite:
    """Emails the link from the member's mailbox. A new invite for the same job replaces the
    previous link. 409 as for an email, or no_calendar, meeting_unavailable,
    unknown_interviewer, slot_in_past."""
    problem: str | None = None
    with tenant_session(_tenant(current, "comms.send", "contacts.view")) as s:
        entries = _visible(s, current, candidate_id)
        entry = next((e for e in entries if e.job_id == body.job_id), None)
        if entry is None:
            raise NotFound
        box = _box(s, current.user_id)
        reason, address = _reason(s, current.user_id, candidate_id, True, box)
        if reason:
            raise Conflict(reason)
        if body.slots:
            if not providers.has_calendar(box.provider, box.scopes):
                raise Conflict("no_calendar")
            if body.slots.meeting in VIDEO and body.slots.meeting not in providers.video(
                    box.provider):
                raise Conflict("meeting_unavailable")
            people = set(body.slots.interviewer_ids)
            if len(identity.emails(s, list(people))) != len(people):
                raise Conflict("unknown_interviewer")
            if min(body.slots.times) <= datetime.now(UTC):
                raise Conflict("slot_in_past")
        token = current.tenant_id.hex + secrets.token_urlsafe(24)  # type: ignore[union-attr]
        link = f"{settings.web_url}/portal/{token}"
        until = datetime.now(UTC) + timedelta(days=PORTAL_DAYS)
        subject, text_ = _portal_email(s, candidate_id, entry.job_title, current.user_id, body,
                                       link, until)
        try:
            sent = providers.send(box.provider, _tokens(s, box), box.email, address, subject,
                                  text_)
        except Expired:
            _expire(s, box.id)
            problem = "mailbox_expired"
        except Failed:
            problem = "send_failed"
        if problem is None:
            # The timeline keeps the email, not the key: colleagues mustn't act as the candidate.
            _record(s, candidate_id, body.job_id, box, current.user_id, sent, subject,
                    text_.replace(link, "[portal link]"))
            s.execute(text("UPDATE comms.portal_invites SET revoked_at = now()"
                           " WHERE pipeline_entry_id = :e AND revoked_at IS NULL"),
                      {"e": entry.id})
            iid = uuid7()
            sl = body.slots
            s.execute(text(
                "INSERT INTO comms.portal_invites (id, tenant_id, candidate_id, job_id,"
                " pipeline_entry_id, created_by, token_hash, expires_at, ask_details,"
                " assessment_name, assessment_url, slot_minutes, slot_interviewer_ids,"
                " slot_meeting, slot_location, slot_notes) VALUES (:id, core.current_tenant_id(),"
                " :c, :j, :e, :u, :h, :x, :d, :an, :au, :sm, :si, :sk, :sl, :sn)"),
                {"id": iid, "c": candidate_id, "j": body.job_id, "e": entry.id,
                 "u": current.user_id, "h": hashlib.sha256(token.encode()).digest(), "x": until,
                 "d": body.ask_details,
                 "an": (body.assessment_name or "").strip() or None if body.assessment_url
                 else None, "au": body.assessment_url,
                 "sm": sl.duration_minutes if sl else None,
                 "si": list(dict.fromkeys(sl.interviewer_ids)) if sl else [],
                 "sk": sl.meeting if sl else None,
                 "sl": (sl.location or "").strip() or None if sl and sl.meeting not in VIDEO
                 else None, "sn": sl.notes if sl else None})
            # shortcut: offered times aren't checked for clashes;
            # check calendars if double-booking shows up.
            for at in sorted(set(sl.times)) if sl else []:
                s.execute(text("INSERT INTO comms.portal_slots (id, tenant_id, invite_id,"
                               " starts_at) VALUES (:id, core.current_tenant_id(), :i, :at)"),
                          {"id": uuid7(), "i": iid, "at": at})
            identity.audit(s, current, "portal.invited", "candidate", candidate_id)
            return _portal_invites(s, [s.execute(text(_PI + " WHERE id = :id"),
                                                          {"id": iid}).one()])[0]
    raise Conflict(problem)


def revoke_portal_invite(current: CurrentSession, invite_id: UUID) -> PortalInvite:
    """The link stops working at once."""
    with tenant_session(_tenant(current, "comms.send")) as s:
        r = s.execute(text(_PI + " WHERE id = :id FOR UPDATE"), {"id": invite_id}).first()
        if r is None:
            raise NotFound
        _visible(s, current, r.candidate_id)
        s.execute(text("UPDATE comms.portal_invites SET revoked_at = now() WHERE id = :id"
                       " AND revoked_at IS NULL"), {"id": invite_id})
        identity.audit(s, current, "portal.revoked", "candidate", r.candidate_id)
        return _portal_invites(s, [s.execute(text(_PI + " WHERE id = :id"),
                                                      {"id": invite_id}).one()])[0]


# The candidate's side: no session; the token names the workspace and is checked by its hash.

def _portal_tenant(token: str) -> UUID:
    try:
        return UUID(hex=token[:32]) if len(token) > 40 else _no_portal()
    except ValueError:
        return _no_portal()


def _no_portal() -> UUID:
    raise NotFound


def _portal_row(s: Session, token: str, lock: bool = False) -> Any:
    if not identity.tenant_active(s):
        raise NotFound
    r = s.execute(text(_PI + " WHERE token_hash = :h" + (" FOR UPDATE" if lock else "")),
                  {"h": hashlib.sha256(token.encode()).digest()}).first()
    if r is None:
        raise NotFound
    return r


def _portal_open(s: Session, token: str, ip: str) -> Any:
    """The invite, locked, while its link still works; rate-limited per address."""
    key = hashlib.sha256(ip.encode()).hexdigest()[:32]
    pipe = _redis.pipeline()
    pipe.incr(f"t:{_portal_tenant(token)}:portal:ip:{key}")
    pipe.expire(f"t:{_portal_tenant(token)}:portal:ip:{key}", 3600, nx=True)
    if int(pipe.execute()[0]) > PORTAL_IP_PER_HOUR:
        raise Conflict("too_many")
    r = _portal_row(s, token, lock=True)
    if _portal_state(r) != "open":
        raise Conflict("link_closed")
    return r


def portal_view(token: str) -> PortalView:
    with tenant_session(_portal_tenant(token)) as s:
        r = _portal_row(s, token)
        if r.opened_at is None:
            s.execute(text("UPDATE comms.portal_invites SET opened_at = now() WHERE id = :id"),
                      {"id": r.id})
        state = _portal_state(r)
        card = bank.cards(s, [r.candidate_id])[r.candidate_id]
        privacy, ai = careers.notice(s)
        live = state in ("open", "completed")
        interview = None
        if live and r.slot_minutes:
            booked = None
            if r.interview_id:
                iv = s.execute(text("SELECT starts_at, ends_at, meeting, location_or_link,"
                                    " status FROM comms.interviews WHERE id = :id"),
                               {"id": r.interview_id}).first()
                if iv and iv.status != "cancelled":
                    booked = PublicBooked(starts_at=iv.starts_at, ends_at=iv.ends_at,
                                          meeting=iv.meeting, where=iv.location_or_link)
            slots = [] if r.interview_id else [
                PublicSlot(id=x.id, starts_at=x.starts_at,
                           ends_at=x.starts_at + timedelta(minutes=r.slot_minutes))
                for x in s.execute(text(
                    "SELECT id, starts_at FROM comms.portal_slots WHERE invite_id = :i"
                    " AND starts_at > now() ORDER BY starts_at"), {"i": r.id})]
            interview = PublicInterview(meeting=r.slot_meeting, minutes=r.slot_minutes,
                                        slots=slots, booked=booked)
        return PortalView(
            company=identity.tenant_name(s),
            job_title=workspace.job_basics(s, [r.job_id])[0].title,
            first_name=(card.full_name.split() or [""])[0], expires_at=r.expires_at,
            state=state, privacy_notice_url=privacy, ai_notice_text=ai,  # type: ignore[arg-type]
            details=PublicDetails(done=r.details_at is not None, full_name=card.full_name,
                                  current_title=card.current_title,
                                  current_company=card.current_company)
            if live and r.ask_details else None,
            assessment=PublicAssessment(name=r.assessment_name or "", url=r.assessment_url,
                                        done=r.assessment_at is not None)
            if live and r.assessment_url else None,
            interview=interview)


def _portal_step(s: Session, invite_id: UUID, step: str) -> None:
    """Tell the inviter; when every step asked for is done, move the status on."""
    r = s.execute(text(_PI + " WHERE id = :id"), {"id": invite_id}).one()
    events.emit(s, "comms.portal", candidate_id=r.candidate_id, job_id=r.job_id,
                user_id=r.created_by, step=step)
    if ((not r.ask_details or r.details_at) and (not r.assessment_url or r.assessment_at)
            and (not r.slot_minutes or r.interview_id)):
        s.execute(text("UPDATE comms.portal_invites SET completed_at = now() WHERE id = :id"),
                  {"id": r.id})
        workspace.advance_status(s, r.pipeline_entry_id,
                                 "in_progress" if r.slot_minutes else "completed",
                                 "Candidate portal")


def portal_details(token: str, body: PortalDetailsIn, resume: tuple[str, str, bytes] | None,
                   ip: str) -> PortalView:
    """Their details, as they confirm them (kept in the change history as from the portal),
    and optionally a new resume. shortcut: the resume is stored, not read into the profile."""
    if not body.consent:
        raise Conflict("consent_required")
    if resume:
        _, mime, data = resume
        if mime not in files.RESUME_TYPES:
            raise Conflict("unsupported_type")
        if not data or len(data) > files.MAX_BYTES["resume"]:
            raise Conflict("too_large")
    t = _portal_tenant(token)
    with tenant_session(t) as s:
        r = _portal_open(s, token, ip)
        if not r.ask_details or r.details_at:
            raise Conflict("already_done")
        # shortcut: change history names the inviter (changed_by must be a member);
        # the source says portal.
        actor = CurrentSession(session_id=r.id, user_id=r.created_by, tenant_id=t)
        bank.update_candidate(s, actor, r.candidate_id, CandidateIn(
            full_name=body.full_name, email=body.email, phone=body.phone,
            current_title=body.current_title, current_company=body.current_company,
            links=[body.link] if body.link else []), "portal", r.id)
        if resume:
            filename, mime, data = resume
            file_id = files.put(s, t, None, filename[:200] or "resume", mime, data, "resume")
            bank.attach_file(s, t, r.candidate_id, file_id)
        privacy, ai = careers.notice(s)
        version = hashlib.sha256(f"{privacy}\n{ai or ''}".encode()).hexdigest()[:12]
        s.execute(text("UPDATE comms.portal_invites SET details_at = now(), consent_version = :v"
                       " WHERE id = :id"), {"id": r.id, "v": version})
        _portal_step(s, r.id, "details")
    return portal_view(token)


def portal_assessment_done(token: str, ip: str) -> PortalView:
    with tenant_session(_portal_tenant(token)) as s:
        r = _portal_open(s, token, ip)
        if not r.assessment_url or r.assessment_at:
            raise Conflict("already_done")
        s.execute(text("UPDATE comms.portal_invites SET assessment_at = now() WHERE id = :id"),
                  {"id": r.id})
        _portal_step(s, r.id, "assessment")
    return portal_view(token)


def portal_pick(token: str, slot_id: UUID, ip: str) -> PortalView:
    """Books the chosen time on the inviter's calendar. 409 cant_book when their calendar
    can't be reached (they're told), slot_gone when that time has passed."""
    problem: str | None = None
    t = _portal_tenant(token)
    with tenant_session(t) as s:
        r = _portal_open(s, token, ip)
        if not r.slot_minutes or r.interview_id:
            raise Conflict("already_done")
        at = s.execute(text("SELECT starts_at FROM comms.portal_slots WHERE id = :s"
                            " AND invite_id = :i AND starts_at > now()"),
                       {"s": slot_id, "i": r.id}).scalar()
        if at is None:
            raise Conflict("slot_gone")
        box = _box(s, r.created_by)
        if box is None or box.status != "active" or not providers.has_calendar(box.provider,
                                                                               box.scopes):
            raise Conflict("cant_book")
        name = bank.cards(s, [r.candidate_id])[r.candidate_id].full_name
        job = workspace.job_basics(s, [r.job_id])[0].title
        body = InterviewIn(job_id=r.job_id, title=f"Interview: {name} for {job}", starts_at=at,
                           duration_minutes=r.slot_minutes,
                           interviewer_ids=list(r.slot_interviewer_ids), meeting=r.slot_meeting,
                           location=r.slot_location, notes=r.slot_notes or "",
                           invite_candidate=_candidate_address(s, r.candidate_id) is not None)
        try:
            iid = _book(s, r.created_by, box, r.candidate_id, r.pipeline_entry_id, body)
        except Expired:
            _expire(s, box.id)
            problem = "cant_book"
        except (Failed, Conflict):  # the calendar failed, or an interviewer has left
            problem = "cant_book"
        if problem is None:
            s.execute(text("UPDATE comms.portal_invites SET interview_id = :iv WHERE id = :id"),
                      {"iv": iid, "id": r.id})
            identity.audit(s, CurrentSession(session_id=r.id, user_id=r.created_by,
                                             tenant_id=t), "interview.scheduled", "candidate",
                           r.candidate_id, {"via": "portal"}, system=True)
            _portal_step(s, r.id, "interview")
    if problem:
        raise Conflict(problem)
    return portal_view(token)


# --- Workers -------------------------------------------------------------------------------

def send_due(tenant_id: UUID) -> int:
    """Sequence steps that are due (every minute), each in its own transaction.
    shortcut: one beat task sends them in turn; lock rows across workers (SKIP LOCKED) when
    more than one runs this."""
    with tenant_session(tenant_id) as s:
        due = list(s.execute(text(
            "SELECT e.id FROM comms.sequence_enrollments e JOIN comms.sequences q"
            " ON q.id = e.sequence_id WHERE e.status = 'active' AND q.active"
            " AND e.next_send_at <= now() ORDER BY e.next_send_at LIMIT 50")).scalars())
    sent = 0
    for eid in due:
        with tenant_session(tenant_id) as s:
            sent += _send_step(s, eid)
    return sent


def _send_step(s: Session, enrollment_id: UUID) -> int:
    e = s.execute(text("SELECT * FROM comms.sequence_enrollments WHERE id = :id"
                       " AND status = 'active' FOR UPDATE"), {"id": enrollment_id}).first()
    if e is None:
        return 0
    step = s.execute(text(
        "SELECT t.subject, t.body FROM comms.sequence_steps st JOIN comms.email_templates t"
        " ON t.id = st.template_id WHERE st.sequence_id = :q AND st.position = :p"),
        {"q": e.sequence_id, "p": e.next_step_position}).first()

    def finish(status: str) -> None:
        s.execute(text("UPDATE comms.sequence_enrollments SET status = :st,"
                       " next_send_at = NULL WHERE id = :id"), {"id": e.id, "st": status})

    if step is None:  # steps removed since
        finish("completed")
        return 0
    box: Any = s.execute(text(_BOX + " WHERE id = :id"), {"id": e.mailbox_id}).first()
    reason, address = _reason(s, e.enrolled_by, e.candidate_id, True, box)
    if reason:
        finish("failed")
        return 0
    values = _values(s, e.candidate_id, e.job_id, e.enrolled_by)
    subject, body = _render(step.subject, values), _render(step.body, values)
    try:
        sent = providers.send(box.provider, _tokens(s, box), box.email, address, subject, body)
    except Expired:
        _expire(s, box.id)
        finish("failed")
        return 0
    except Failed:  # try again in an hour
        s.execute(text("UPDATE comms.sequence_enrollments SET next_send_at = now()"
                       " + interval '1 hour' WHERE id = :id"), {"id": e.id})
        return 0
    _record(s, e.candidate_id, e.job_id, box, e.enrolled_by, sent, subject, body, e.id)
    nxt = s.execute(text("SELECT delay_days FROM comms.sequence_steps WHERE sequence_id = :q"
                         " AND position = :p"),
                    {"q": e.sequence_id, "p": e.next_step_position + 1}).scalar()
    if nxt is None:
        s.execute(text("UPDATE comms.sequence_enrollments SET status = 'completed',"
                       " next_step_position = NULL, next_send_at = NULL WHERE id = :id"),
                  {"id": e.id})
    else:
        s.execute(text("UPDATE comms.sequence_enrollments SET next_step_position ="
                       " next_step_position + 1, next_send_at = now() + make_interval(days => :d)"
                       " WHERE id = :id"), {"id": e.id, "d": nxt})
    return 1


def check_replies(tenant_id: UUID) -> int:
    """Look for candidates' replies in recent threads (every 5 minutes). A reply is saved,
    stops the candidate's sequence and notifies the mailbox's owner."""
    with tenant_session(tenant_id) as s:
        threads = s.execute(text(
            "SELECT m.mailbox_id, m.thread_id, m.candidate_id, m.job_id, m.subject,"
            " min(m.sent_at) AS since FROM comms.messages m JOIN comms.mailbox_connections b"
            " ON b.id = m.mailbox_id WHERE m.direction = 'outbound' AND m.status = 'sent'"
            " AND b.status = 'active' AND m.sent_at > :after AND m.thread_id IS NOT NULL"
            " GROUP BY 1, 2, 3, 4, 5 ORDER BY 1"),
            {"after": datetime.now(UTC) - REPLY_WINDOW}).all()
    by_box: dict[UUID, list[Any]] = {}
    for t in threads:
        by_box.setdefault(t.mailbox_id, []).append(t)
    found = 0
    for box_id, mine in by_box.items():
        with tenant_session(tenant_id) as s:
            found += _replies(s, box_id, mine)
    return found


def _replies(s: Session, box_id: UUID, threads: list[Any]) -> int:
    box: Any = s.execute(text(_BOX + " WHERE id = :id"), {"id": box_id}).first()
    try:
        tokens = _tokens(s, box)
    except Expired:
        _expire(s, box_id)
        return 0
    except Failed:
        return 0
    # The test mailbox matches replies by sender, so it needs the candidates' addresses.
    who = (bank.primary_contacts(s, list({t.candidate_id for t in threads}))
           if box.provider == "test" else {})
    found = 0
    for t in threads:
        try:
            got = providers.replies(box.provider, tokens, box.email, t.thread_id, t.subject or "",
                                    t.since, who.get(t.candidate_id, {}).get("email"))
        except Expired:
            _expire(s, box_id)
            break
        except Failed:
            continue
        known = set(s.execute(text(
            "SELECT provider_message_id FROM comms.messages WHERE mailbox_id = :b"
            " AND provider_message_id = ANY(:ids)"),
            {"b": box_id, "ids": [m.message_id for m in got]}).scalars())
        for m in got:
            if m.message_id in known:
                continue
            known.add(m.message_id)
            s.execute(text(
                "INSERT INTO comms.messages (id, tenant_id, candidate_id, job_id, mailbox_id,"
                " direction, provider_message_id, thread_id, subject, body_preview, status,"
                " sent_at) VALUES (:id, core.current_tenant_id(), :c, :j, :b, 'inbound', :pm,"
                " :th, :s, :p, 'received', :at)"),
                {"id": uuid7(), "c": t.candidate_id, "j": t.job_id, "b": box_id,
                 "pm": m.message_id, "th": t.thread_id, "s": m.subject, "p": m.preview[:PREVIEW],
                 "at": m.received_at})
            s.execute(text("UPDATE comms.sequence_enrollments SET status = 'stopped_reply',"
                           " next_send_at = NULL WHERE candidate_id = :c AND status = 'active'"),
                      {"c": t.candidate_id})
            events.emit(s, "comms.replied", candidate_id=t.candidate_id, user_id=box.user_id,
                        job_id=t.job_id)
            found += 1
    return found


# --- Privacy -------------------------------------------------------------------------------

def candidate_messages(s: Session, candidate_id: UUID) -> list[Message]:
    """For a data export. (Deleting a candidate deletes their messages: ON DELETE CASCADE.)"""
    return _messages(s, candidate_id)



def candidate_portal_invites(s: Session, candidate_id: UUID) -> list[PortalInvite]:
    """For a data export. (Deleted with the candidate: ON DELETE CASCADE.)"""
    rows = s.execute(text(_PI + " WHERE candidate_id = :c ORDER BY created_at DESC"),
                     {"c": candidate_id}).all()
    return _portal_invites(s, list(rows))


def candidate_interviews(s: Session, candidate_id: UUID) -> list[Interview]:
    """For a data export. (Deleted with the candidate: ON DELETE CASCADE.)
    shortcut: the events stay in the organisers' calendars; they remove them there."""
    rows = s.execute(text(_IV + " WHERE candidate_id = :c ORDER BY starts_at DESC"),
                     {"c": candidate_id}).all()
    return _interviews(s, None, list(rows))
