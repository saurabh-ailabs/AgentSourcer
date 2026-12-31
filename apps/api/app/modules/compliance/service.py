"""Privacy requests and retention (PRD §9.5, DATA_MODEL §14.3, §15). The module's only entry
point.

A permanent delete runs through each owning module's service, then blocks the person's email,
phone and profile links so no upload, import or sourcing run adds them again. An export
gathers what the workspace holds on them. A nightly job removes sourced people whose source
retention ran out and who never reached a pipeline.
"""

import csv
import io
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core import files
from app.core.tenant import shared_session, tenant_session
from app.modules.bank import service as bank
from app.modules.bank.schemas import CandidateIn, ExternalProfile
from app.modules.compliance.schemas import (
    AuditEntry,
    AuditFilter,
    AuditPage,
    Block,
    BlockIn,
    CandidateExport,
    DataRequest,
    Privacy,
)
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden, NotFound
from app.modules.workspace import service as workspace

log = logging.getLogger(__name__)


def _admin(current: CurrentSession) -> UUID:
    """Privacy requests touch every job, so they need data.export and whole-workspace reach."""
    if (current.tenant_id is None or not identity.has_permission(current, "data.export")
            or identity.access(current).scope != "tenant"):
        raise Forbidden
    return current.tenant_id


# --- The block list ------------------------------------------------------------------------

def _blocked_hashes(s: Session, hashes: list[bytes]) -> set[bytes]:
    """The kind is inside each HMAC, so the hash alone identifies the entry. RLS shows this
    workspace's rows and the platform-wide ones."""
    if not hashes:
        return set()
    return {bytes(h) for h in s.execute(text(
        "SELECT value_hmac FROM compliance.suppression_list WHERE value_hmac = ANY(:h)"),
        {"h": hashes}).scalars()}


def blocked(s: Session, body: CandidateIn) -> bool:
    return bool(_blocked_hashes(s, [h for _, h in bank.person_keys(s, body)]))


def is_blocked(s: Session, kind: str, value: str) -> bool:
    """One email or phone on the block list (before writing to someone)."""
    return bool(_blocked_hashes(s, [bank.lookup_key(s, kind, value)[1]]))


def check(s: Session, body: CandidateIn) -> None:
    """Before adding someone: 409 suppressed when they asked to be removed."""
    if blocked(s, body):
        raise Conflict("suppressed")


def allowed_external(s: Session, found: list[ExternalProfile]) -> list[ExternalProfile]:
    """Drop people found on public sources whose profile page is blocked."""
    keys = {x.url: [bank.url_key(u)[1] for u in (x.url, *x.links)] for x in found}
    bad = _blocked_hashes(s, [h for hs in keys.values() for h in hs])
    return [x for x in found if not bad.intersection(keys[x.url])]


def allowed_profiles(s: Session, profile_ids: list[UUID]) -> set[UUID]:
    """Of these (common bank) profiles, the ones whose links aren't blocked."""
    links = bank.link_keys(s, profile_ids)
    bad = _blocked_hashes(s, [h for ks in links.values() for _, h in ks])
    return {p for p in profile_ids if not bad.intersection(h for _, h in links.get(p, []))}


def _suppress(s: Session, tenant_id: UUID, user_id: UUID, keys: list[tuple[str, bytes]],
              reason: str) -> None:
    for kind, h in keys:
        s.execute(text(
            "INSERT INTO compliance.suppression_list (id, tenant_id, kind, value_hmac, reason,"
            " created_by) VALUES (:id, :t, :k, :h, :r, :u)"
            " ON CONFLICT (tenant_id, kind, value_hmac) DO NOTHING"),
            {"id": uuid7(), "t": tenant_id, "k": kind, "h": h, "r": reason, "u": user_id})


def add_block(current: CurrentSession, body: BlockIn) -> None:
    """Block someone by email, phone or profile link before they're ever added."""
    t = _admin(current)
    with tenant_session(t) as s:
        _suppress(s, t, current.user_id, [bank.lookup_key(s, body.kind, body.value)],
                  "requested")
        identity.audit(s, current, "privacy.block_added", "tenant", t, {"kind": body.kind})


def remove_block(current: CurrentSession, block_id: UUID) -> None:
    t = _admin(current)
    with tenant_session(t) as s:
        if s.execute(text("DELETE FROM compliance.suppression_list WHERE id = :id"
                          " AND tenant_id = :t RETURNING id"), {"id": block_id, "t": t}
                     ).first() is None:
            raise NotFound
        identity.audit(s, current, "privacy.block_removed", "tenant", t)


def privacy(current: CurrentSession) -> Privacy:
    """Settings → Privacy: the block list and the request log."""
    with tenant_session(_admin(current)) as s:
        blocks = s.execute(text(
            "SELECT id, kind, reason, created_at, created_by, tenant_id IS NULL AS platform"
            " FROM compliance.suppression_list ORDER BY created_at DESC")).all()
        reqs = s.execute(text(
            "SELECT id, type, status, received_at, completed_at, handled_by"
            " FROM compliance.data_requests ORDER BY received_at DESC LIMIT 200")).all()
        who = identity.names(s, list({r.created_by for r in blocks if r.created_by}
                                     | {r.handled_by for r in reqs if r.handled_by}))
    # shortcut: the whole block list at once; page it when a workspace holds thousands.
    return Privacy(
        blocks=[Block(id=r.id, kind=r.kind, reason=r.reason, created_at=r.created_at,
                      created_by_name=who.get(r.created_by), platform=r.platform)
                for r in blocks],
        requests=[DataRequest(id=r.id, type=r.type, status=r.status,
                              received_at=r.received_at, completed_at=r.completed_at,
                              handled_by_name=who.get(r.handled_by)) for r in reqs])


# --- The audit log screen (PRD §5.6) -------------------------------------------------------

AUDIT_PAGE = 50
AUDIT_EXPORT_MAX = 50_000


def _auditor(current: CurrentSession) -> UUID:
    """The audit log covers the whole workspace: audit.view and whole-workspace reach."""
    if (current.tenant_id is None or not identity.has_permission(current, "audit.view")
            or identity.access(current).scope != "tenant"):
        raise Forbidden
    return current.tenant_id


def _entries(s: Session, f: AuditFilter, before: tuple[datetime, int] | None,
             limit: int) -> list[AuditEntry]:
    rows = identity.audit_entries(s, f.model_dump(), before, limit)
    by_kind: dict[str, set[UUID]] = {}
    for r in rows:
        if r.object_type and r.object_id:
            by_kind.setdefault(r.object_type, set()).add(r.object_id)
    named: dict[tuple[str, UUID], str] = {}
    for kind, ids in by_kind.items():
        if kind == "candidate":
            found = {k: v.full_name for k, v in bank.cards(s, list(ids)).items()}
        else:
            found = (workspace.object_names(s, kind, list(ids))
                     or identity.object_names(s, kind, list(ids)))
        named |= {(kind, k): v for k, v in found.items()}
    actors = identity.names(s, list({r.actor_id for r in rows if r.actor_id}))
    return [AuditEntry(
        id=r.id, created_at=r.created_at, actor_type=r.actor_type, actor_id=r.actor_id,
        actor_name=actors.get(r.actor_id) if r.actor_id else None, action=r.action,
        object_type=r.object_type, object_id=r.object_id,
        object_name=named.get((r.object_type, r.object_id)) if r.object_id else None,
        metadata={k: str(v) for k, v in r.metadata.items()}, ip=r.ip) for r in rows]


def audit_log(current: CurrentSession, f: AuditFilter, cursor: str | None) -> AuditPage:
    before = None
    if cursor:
        try:
            at, _, row_id = cursor.rpartition("|")
            before = (datetime.fromisoformat(at), int(row_id))
        except ValueError:
            raise NotFound from None
    with tenant_session(_auditor(current)) as s:
        items = _entries(s, f, before, AUDIT_PAGE + 1)
    more = len(items) > AUDIT_PAGE
    items = items[:AUDIT_PAGE]
    last = items[-1] if more else None
    return AuditPage(items=items,
                     next_cursor=f"{last.created_at.isoformat()}|{last.id}" if last else None)


def audit_csv(current: CurrentSession, f: AuditFilter) -> str:
    """The filtered log as CSV (names as shown on screen). The export is itself logged."""
    with tenant_session(_auditor(current)) as s:
        # shortcut: one query of up to 50k rows; stream in pages if workspaces log more a year.
        items = _entries(s, f, None, AUDIT_EXPORT_MAX)
        identity.audit(s, current, "audit.exported", "tenant", current.tenant_id or UUID(int=0),
                       {"rows": str(len(items))})
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["time_utc", "actor_type", "actor", "action", "object_type", "object",
                "object_id", "details", "ip"])
    for e in items:
        w.writerow([e.created_at.astimezone(UTC).isoformat(), e.actor_type, e.actor_name or "",
                    e.action, e.object_type or "", e.object_name or "", e.object_id or "",
                    "; ".join(f"{k}={v}" for k, v in e.metadata.items()), e.ip or ""])
    return out.getvalue()


# --- Requests from a person ----------------------------------------------------------------

def _log(s: Session, current: CurrentSession, kind: str) -> None:
    """The request, done on the spot. No subject details: the log only proves it was done."""
    s.execute(text(
        "INSERT INTO compliance.data_requests (id, tenant_id, type, status, handled_by,"
        " completed_at) VALUES (:id, :t, :k, 'completed', :u, now())"),
        {"id": uuid7(), "t": current.tenant_id, "k": kind, "u": current.user_id})


def export_candidate(current: CurrentSession, candidate_id: UUID) -> CandidateExport:
    from app.modules.careers import service as careers  # here: careers imports intake → this
    from app.modules.comms import service as comms  # here: comms imports this module

    with tenant_session(_admin(current)) as s:
        bank.owner_of(s, candidate_id)  # another workspace's candidate: 404
        # Contacts follow the usual rule (DATA_MODEL §7): in a pipeline, and contacts.view.
        reveal = (identity.has_permission(current, "contacts.view")
                  and workspace.in_any_pipeline(s, candidate_id))
        out = CandidateExport(
            exported_at=datetime.now(UTC), candidate=bank.get_candidate(s, candidate_id, reveal),
            jobs=workspace.candidate_entries(s, current, candidate_id),
            notes=workspace.notes(s, candidate_id),
            applications=careers.candidate_records(s, candidate_id),
            emails=comms.candidate_messages(s, candidate_id),
            interviews=comms.candidate_interviews(s, candidate_id),
            portal_invites=comms.candidate_portal_invites(s, candidate_id))
        _log(s, current, "export")
        identity.audit(s, current, "candidate.exported", "candidate", candidate_id)
        return out


def _forget(s: Session, candidate_id: UUID) -> list[tuple[str, bytes]]:
    from app.modules.careers import service as careers  # here: both import this module
    from app.modules.intake import service as intake
    from app.modules.notifications import service as notifications

    careers.forget_candidate(s, candidate_id)
    notifications.forget_candidate(s, candidate_id)
    workspace.forget_candidate(s, candidate_id)
    parse_files = intake.forget_candidate(s, candidate_id)
    gone = bank.forget_candidate(s, candidate_id)
    files.delete(s, list(dict.fromkeys(gone.file_ids + parse_files)))
    return gone.keys


def delete_candidate(current: CurrentSession, candidate_id: UUID) -> None:
    """Permanent: the profile, contacts, history, jobs, notes, matches and files go, and the
    person is blocked from being added again. A common-bank profile stays for the platform."""
    t = _admin(current)
    with tenant_session(t) as s:
        bank.owner_of(s, candidate_id)
        _suppress(s, t, current.user_id, _forget(s, candidate_id), "deleted")
        _log(s, current, "delete")
        identity.audit(s, current, "candidate.deleted", "candidate", candidate_id)


# --- Retention (nightly) -------------------------------------------------------------------

def purge(tenant_id: UUID) -> int:
    """Sourced people past their source's retention who never reached a pipeline or a talent
    pool are removed (not blocked: they may be found again later). Raw source payloads past
    retention are cleared for everyone else."""
    with tenant_session(tenant_id) as s:
        bank.clear_expired_raw(s)
        expired = bank.expired_sourced(s)
        kept = workspace.in_pipelines(s, expired)
        gone = [c for c in expired if c not in kept]
        for c in gone:
            _forget(s, c)
    return len(gone)


def purge_all() -> None:
    with shared_session() as s:
        bank.clear_expired_raw(s)
    for t in identity.tenant_ids():
        n = purge(t)
        if n:
            log.info("retention purge removed %s candidates in tenant %s", n, t)
