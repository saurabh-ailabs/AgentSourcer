"""Intake: getting candidates into the workspace (PRD §6.4). The module's only entry point.

Manual add with duplicate checks (the workspace's duplicate rules), resume upload
(resumes.py) and Excel / CSV import (imports.py); applications later. It joins the bank
(who the person is) and workspace (their jobs) in one transaction.
"""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.tenant import tenant_session
from app.modules.bank import service as bank
from app.modules.bank.schemas import CandidateIn, Duplicate, DuplicateRules
from app.modules.compliance import service as compliance
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden, NotFound
from app.modules.intake import imports, resumes, talent
from app.modules.intake.schemas import AddCandidate, CandidateDetail, JobCandidate, ScoredEntry
from app.modules.sourcing import service as sourcing
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import (
    CandidateEntry,
    MoveIn,
    Note,
    PipelineEntry,
    Source,
)

# Resume upload, kept in resumes.py; reached through these names only.
start_uploads = resumes.start_uploads
uploaded = resumes.uploaded
statuses = resumes.statuses
job_parses = resumes.job_parses
process_resume = resumes.process
review_resume = resumes.review
confirm_resume = resumes.confirm
dismiss_resume = resumes.set_dismissed
forget_candidate = resumes.forget
enrich_applicant = resumes.enrich

# Excel / CSV import, kept in imports.py.
start_import = imports.start
import_uploaded = imports.uploaded
read_import = imports.read
set_import_mapping = imports.set_mapping
validate_import = imports.validate
run_import = imports.run
import_rows = imports.import_rows
get_import = imports.get
import_status = imports.status
recent_imports = imports.recent
import_error_file = imports.error_file_url
import_duplicates = imports.duplicates
approve_duplicates = imports.approve
skip_duplicates = imports.skip
undo_duplicates = imports.undo
IMPORT_TEMPLATE = imports.TEMPLATE_HEADERS

# Talent bank screen, kept in talent.py.
bank_search = talent.search
bank_options = talent.options
bank_change_tags = talent.change_tags
bank_undo_tags = talent.undo_tags
bank_add_to_job = talent.add_to_job
bank_undo_add = talent.undo_add
bank_export = talent.export
bank_parse_filter = talent.parse_filter
bank_saved_searches = talent.saved_searches
bank_alerts = talent.alerts
bank_save_search = talent.save_search
bank_update_search = talent.update_search
bank_delete_search = talent.delete_search
bank_search_seen = talent.search_seen
bank_create_pool = talent.create_pool
bank_rename_pool = talent.rename_pool
bank_delete_pool = talent.delete_pool
bank_add_to_pool = talent.add_to_pool
bank_remove_from_pool = talent.remove_from_pool


def duplicate_rules(current: CurrentSession) -> DuplicateRules:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        return DuplicateRules(rules=bank.duplicate_rules(s))


def set_duplicate_rules(current: CurrentSession, body: DuplicateRules) -> DuplicateRules:
    # Workspace admins (people who manage members) set how duplicates are recognised.
    with tenant_session(_tenant(current, "users.manage")) as s:
        bank.set_duplicate_rules(s, current, body)
        return DuplicateRules(rules=bank.duplicate_rules(s))


def _tenant(current: CurrentSession, permission: str) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, permission):
        raise Forbidden
    return current.tenant_id


def _with_card(s: Session, current: CurrentSession, e: PipelineEntry) -> JobCandidate:
    score = sourcing.job_scores(s, workspace.visible_job(s, current, e.job_id), [e.candidate_id])
    clash = workspace.clashes(s, current, [e.candidate_id], exclude_job=e.job_id)
    return JobCandidate(**e.model_dump(), candidate=bank.cards(s, [e.candidate_id])[e.candidate_id],
                        match=score.get(e.candidate_id), clashes=clash.get(e.candidate_id, []))


def duplicates(current: CurrentSession, body: CandidateIn) -> list[Duplicate]:
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        return bank.find_duplicates(s, body)


def add_to_job(current: CurrentSession, job_id: UUID, body: AddCandidate) -> JobCandidate:
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        workspace.visible_job(s, current, job_id)
        source: Source
        if body.existing_id:
            candidate_id = body.existing_id
            bank.owner_of(s, candidate_id)  # exists in this tenant
            source = "bank"
        else:
            assert body.candidate
            compliance.check(s, body.candidate)
            found = bank.find_duplicates(s, body.candidate)
            # Same email, phone or profile link is the same person: add them, don't copy.
            if found and (not body.keep_separate or any(d.reason != "name" for d in found)):
                raise Conflict("duplicate")
            candidate_id = bank.create_candidate(s, current, body.candidate, "manual")
            bank.keep_separate(s, current, candidate_id, [d.candidate_id for d in found])
            identity.audit(s, current, "candidate.created", "candidate", candidate_id,
                           {"origin": "manual"})
            source = "manual"
        entry = workspace.add_to_pipeline(s, current, job_id, candidate_id, source)
        if body.note:
            workspace.add_note(s, current, candidate_id, body.note)
        return _with_card(s, current, entry)



def add_applicant(s: Session, actor: CurrentSession, job_id: UUID, person: CandidateIn,
                  file_id: UUID | None, source: Source) -> tuple[UUID, UUID | None, bool] | None:
    """An application (PRD §6.7), in the caller's transaction, acting as the job's owner.
    The same email, phone or link is the same person: they join the job and get the resume.
    Returns (candidate, pipeline entry or None if already in the job, newly created), or None
    for someone on the block list (they asked to be removed; nothing is stored)."""
    assert actor.tenant_id
    if compliance.blocked(s, person):
        return None
    same = [d for d in bank.find_duplicates(s, person) if d.reason != "name"]
    if same:
        candidate_id, new = same[0].candidate_id, False
    else:
        # A name-only match stays a possible duplicate for a person to check.
        candidate_id, new = bank.create_candidate(s, actor, person, source), True
        identity.audit(s, actor, "candidate.created", "candidate", candidate_id,
                       {"origin": source}, system=True)
    if file_id:
        bank.attach_file(s, actor.tenant_id, candidate_id, file_id)
    try:
        entry_id: UUID | None = workspace.add_to_pipeline(s, actor, job_id, candidate_id,
                                                          source).id
    except Conflict as e:
        if str(e) != "already_in_job":
            raise
        entry_id = None
    return candidate_id, entry_id, new

def job_candidates(current: CurrentSession, job_id: UUID) -> list[JobCandidate]:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        entries = workspace.pipeline(s, current, job_id)
        ids = [e.candidate_id for e in entries]
        cards = bank.cards(s, ids)
        scores = sourcing.job_scores(s, workspace.visible_job(s, current, job_id), ids)
        clash = workspace.clashes(s, current, ids, exclude_job=job_id)
        return [JobCandidate(**e.model_dump(), candidate=cards[e.candidate_id],
                             match=scores.get(e.candidate_id),
                             clashes=clash.get(e.candidate_id, [])) for e in entries]


def move(current: CurrentSession, entry_id: UUID, body: MoveIn) -> JobCandidate:
    with tenant_session(_tenant(current, "pipeline.move")) as s:
        return _with_card(s, current, workspace.move(s, current, entry_id, body))


def _visible(s: Session, current: CurrentSession, candidate_id: UUID) -> list[CandidateEntry]:
    """The candidate's visible jobs; NotFound unless the member may see the candidate at all:
    whole-workspace access, their owner, or one of their jobs in reach."""
    owner = bank.owner_of(s, candidate_id)
    entries = workspace.candidate_entries(s, current, candidate_id)
    if not entries and owner != current.user_id and identity.access(current).scope != "tenant":
        raise NotFound
    return entries


def get_candidate(current: CurrentSession, candidate_id: UUID) -> CandidateDetail:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        entries = _visible(s, current, candidate_id)
        # Contacts only for someone in a pipeline, to a role with contacts.view (DATA_MODEL §7).
        reveal = (identity.has_permission(current, "contacts.view")
                  and workspace.in_any_pipeline(s, candidate_id))
        c = bank.get_candidate(s, candidate_id, reveal)
        if c.contacts:  # viewing contact details is a sensitive action (PRD §13)
            identity.audit(s, current, "candidate.contacts_viewed", "candidate", candidate_id)
        scored = [ScoredEntry(**e.model_dump(), match=sourcing.job_scores(
            s, workspace.visible_job(s, current, e.job_id), [candidate_id]).get(candidate_id))
            for e in entries]
        return CandidateDetail(**c.model_dump(), entries=scored,
                               notes=workspace.notes(s, candidate_id),
                               clashes=workspace.clashes(s, current, [candidate_id])
                               .get(candidate_id, []))


def add_note(current: CurrentSession, candidate_id: UUID, body: str) -> Note:
    with tenant_session(_tenant(current, "feedback.give")) as s:
        _visible(s, current, candidate_id)
        return workspace.add_note(s, current, candidate_id, body)


def resume_url(current: CurrentSession, candidate_id: UUID, file_id: UUID) -> str:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        _visible(s, current, candidate_id)
        return resumes.resume_url(s, candidate_id, file_id)
