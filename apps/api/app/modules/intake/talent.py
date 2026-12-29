"""The talent bank screen (PRD §8.5): search everyone in the workspace, tag them, add them to
jobs in bulk, export them, and turn a sentence into filters. Reached through intake/service.py.

Visibility is the profile page's: whole-workspace access sees every candidate; anyone else sees
the ones they own or that sit in a job they can see.
"""

import csv
import io
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.tenant import tenant_session
from app.modules.bank import service as bank
from app.modules.bank.schemas import BankFilter, BankPage, TagChange
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden
from app.modules.intake.schemas import (
    AddToJobIn,
    AddToJobOut,
    BankOptions,
    BankSelection,
    ParsedFilter,
    TagsIn,
)
from app.modules.llm import service as llm
from app.modules.llm.schemas import NlFilter
from app.modules.taxonomy import service as taxonomy
from app.modules.workspace import service as workspace

EXPORT_CAP = 5000  # shortcut: one CSV in memory; stream it if exports grow past this


def _tenant(current: CurrentSession, permission: str) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, permission):
        raise Forbidden
    return current.tenant_id


def _reach(s: Session, current: CurrentSession) -> dict[str, Any]:
    """The narrowing for bank.search / bank.visible_ids: nothing for whole-workspace access."""
    if identity.access(current).scope == "tenant":
        return {}
    return {"only_owner": current.user_id, "only_ids": workspace.visible_candidate_ids(s, current)}


def search(current: CurrentSession, f: BankFilter, offset: int) -> BankPage:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        return bank.search(s, f, offset=offset, **_reach(s, current))


def options(current: CurrentSession) -> BankOptions:
    tenant_id = _tenant(current, "candidates.view")
    with tenant_session(tenant_id) as s:
        tags = bank.tags(s)
    return BankOptions(tags=tags, ai=llm.available(tenant_id),
                       can_export=identity.has_permission(current, "data.export"),
                       can_edit=identity.has_permission(current, "pipeline.move"))


def _picked(s: Session, current: CurrentSession, sel: BankSelection, cap: int = 500) -> list[UUID]:
    """The selected candidates the member may reach: the ids given, or every match of the
    filter (up to cap)."""
    reach = _reach(s, current)
    if sel.filter is not None:
        return [r.id for r in bank.search(s, sel.filter, limit=cap, **reach).rows]
    return bank.visible_ids(s, sel.ids, **reach)


def change_tags(current: CurrentSession, body: TagsIn) -> TagChange:
    t = _tenant(current, "pipeline.move")
    with tenant_session(t) as s:
        ids = _picked(s, current, body)
        change = bank.change_tags(s, current, ids, body.add, body.remove)
        identity.audit(s, current, "bank.tagged", "tenant", t,
                       {"added": str(len(change.added)), "removed": str(len(change.removed))})
        return change


def undo_tags(current: CurrentSession, change: TagChange) -> None:
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        allowed = set(bank.visible_ids(
            s, [p.candidate_id for p in change.added + change.removed], **_reach(s, current)))
        bank.undo_tags(s, current, TagChange(
            added=[p for p in change.added if p.candidate_id in allowed],
            removed=[p for p in change.removed if p.candidate_id in allowed]))


def add_to_job(current: CurrentSession, body: AddToJobIn) -> AddToJobOut:
    t = _tenant(current, "pipeline.move")
    workspace.get_job(current, body.job_id)  # 404 for a job out of reach, even with no one picked
    with tenant_session(t) as s:
        ids = _picked(s, current, body)
        entries, already = [], 0
        for cid in ids:
            try:
                entries.append(workspace.add_to_pipeline(s, current, body.job_id, cid, "bank").id)
            except Conflict as e:
                if str(e) != "already_in_job":
                    raise
                already += 1
        identity.audit(s, current, "pipeline.bulk_added", "job", body.job_id,
                       {"count": str(len(entries))})
        return AddToJobOut(entry_ids=entries, added=len(entries), already=already)


def undo_add(current: CurrentSession, entry_ids: list[UUID]) -> int:
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        return workspace.remove_new_entries(s, current, entry_ids)


def _cell(v: object) -> str:
    """A CSV cell that spreadsheet apps won't run as a formula (CSV injection)."""
    text = "" if v is None else str(v)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def export(current: CurrentSession, sel: BankSelection) -> str:
    """CSV of the selection. Email and phone only for a role with contacts.view, and only for
    candidates in a pipeline (DATA_MODEL §7)."""
    t = _tenant(current, "data.export")
    with tenant_session(t) as s:
        reach = _reach(s, current)
        f = sel.filter if sel.filter is not None else BankFilter()
        within = None if sel.filter is not None else sel.ids
        rows = bank.search(s, f, limit=EXPORT_CAP, within=within, **reach).rows
        contacts_ok = identity.has_permission(current, "contacts.view")
        contacts = {}
        if contacts_ok:
            ids = list(workspace.in_pipelines(s, [r.id for r in rows]))
            contacts = bank.primary_contacts(s, ids)
        identity.audit(s, current, "bank.exported", "tenant", t,
                       {"count": str(len(rows))})
    out = io.StringIO()
    w = csv.writer(out)
    head = ["Name", "Current title", "Current company", "Location", "Experience (years)",
            "Source", "Owner", "Added", "Tags"]
    w.writerow(head + (["Email", "Phone"] if contacts_ok else []))
    for r in rows:
        years = round(r.total_experience_months / 12, 1) if r.total_experience_months else None
        line = [r.full_name, r.current_title, r.current_company,
                r.location.name if r.location else None, years, r.origin, r.owner_name,
                r.added_at.date().isoformat(), ", ".join(t.name for t in r.tags)]
        if contacts_ok:
            c = contacts.get(r.id, {})
            line += [c.get("email"), c.get("phone")]
        w.writerow([_cell(v) for v in line])
    return out.getvalue()


def parse_filter(current: CurrentSession, sentence: str) -> ParsedFilter:
    """One small AI call (cached per workspace) turns the sentence into filters; skills and
    places are then matched against the taxonomy. The user sees them before they apply."""
    tenant_id = _tenant(current, "candidates.view")
    try:
        raw = llm.run(tenant_id, "filter.nl_to_query", sentence)
    except llm.LlmUnavailable as e:
        raise Conflict(f"ai_{e.reason}") from e
    assert isinstance(raw, NlFilter)
    exact = taxonomy.skills_by_labels(raw.skills)
    skills, places, unmatched = [], [], []
    for label in raw.skills[:20]:
        sid = exact.get(" ".join(label.lower().split()))
        found = list(taxonomy.get_skills([sid]).values()) if sid else \
            taxonomy.search_skills(label, 1)
        if found:
            skills.append(found[0])
        else:
            unmatched.append(label)
    for label in raw.locations[:20]:
        hit = taxonomy.search_places(label, 1)
        if hit:
            places.append(hit[0])
        else:
            unmatched.append(label)
    def years(v: float | None) -> float | None:
        return None if v is None else min(max(v, 0), 70)

    f = BankFilter(q=(raw.keywords or "")[:200], skill_ids=[k.id for k in skills],
                   skills_mode=raw.skills_mode, location_ids=[p.id for p in places],
                   experience_min=years(raw.experience_min),
                   experience_max=years(raw.experience_max), company=(raw.company or "")[:200])
    return ParsedFilter(filter=f, skills=skills, locations=places, ignored=raw.ignored[:10],
                        unmatched=unmatched)
