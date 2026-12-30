from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.modules.bank.schemas import (
    BankFilter,
    BankRow,
    Candidate,
    CandidateCard,
    CandidateIn,
    Duplicate,
    History,
    Pool,
    TagCount,
)
from app.modules.sourcing.schemas import JobScore
from app.modules.taxonomy.schemas import Place, Skill
from app.modules.workspace.schemas import CandidateEntry, Clash, Note, PipelineEntry


class AddCandidate(BaseModel):
    """Add a new person (candidate) or one already in the bank (existing_id) to a job.

    A new person who may already be in the bank is refused with 409 "duplicate" unless
    keep_separate says the recruiter checked and they are someone else (PRD §6.4).
    """

    candidate: CandidateIn | None = None
    existing_id: UUID | None = None
    keep_separate: bool = False
    note: str | None = None

    @model_validator(mode="after")
    def _one(self) -> "AddCandidate":
        if (self.candidate is None) == (self.existing_id is None):
            raise ValueError("send candidate or existing_id")
        if self.note is not None:
            self.note = self.note.strip()[:5000] or None
        return self


class JobCandidate(PipelineEntry):
    candidate: CandidateCard
    match: JobScore | None  # how well they fit this job (None: no profile to score yet)
    clashes: list[Clash]  # other people's open jobs they're active in (PRD §6.8)


class ScoredEntry(CandidateEntry):
    match: JobScore | None


class CandidateDetail(Candidate):
    entries: list[ScoredEntry]
    notes: list[Note]
    clashes: list[Clash]


class TalentRow(BankRow):
    clashes: list[Clash]


class TalentPage(BaseModel):
    total: int
    rows: list[TalentRow]


# --- Resume upload (PRD §6.4, §8.4) ---------------------------------------------------------


class UploadIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    mime_type: str = Field(max_length=100)
    size_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # computed by the browser, checked later


class UploadsIn(BaseModel):
    files: list[UploadIn] = Field(min_length=1, max_length=50)


class Upload(BaseModel):
    parse_id: UUID
    upload_url: str  # signed PUT, valid 15 minutes


ParseStatus = Literal["uploading", "queued", "parsed", "needs_review", "failed"]
# Field keys the review screen highlights; "ai" means the LLM step didn't run.
LowField = Literal["full_name", "contact", "current_title", "current_company", "location",
                   "history", "ai"]


class ResumeParse(BaseModel):
    id: UUID
    filename: str
    status: ParseStatus
    error: str | None  # unsupported_type, no_text, ocr_unavailable, too_large, ... or the
    #                    reason the LLM didn't run (no_key, budget, provider, invalid)
    candidate_id: UUID | None
    candidate_name: str | None
    created_at: datetime


class Draft(BaseModel):
    """What parsing found, for the review form. Contacts only for a role with contacts.view."""
    full_name: str | None
    email: str | None
    phone: str | None
    current_title: str | None
    current_company: str | None
    location: Place | None
    experience_years: float | None
    links: list[str]


class ParseReview(ResumeParse):
    draft: Draft
    low: list[LowField]
    duplicates: list[Duplicate]
    history: History
    file_url: str  # the uploaded resume, to check the fields against (signed, 15 minutes)


# --- Excel / CSV import (PRD §6.4) ------------------------------------------------------------

# Columns a sheet can map to. first/last name are joined when there is no full name column;
# "job" picks one of an event's jobs per row.
ImportField = Literal["full_name", "first_name", "last_name", "email", "phone", "current_title",
                      "current_company", "location", "experience_years", "linkedin", "website",
                      "other_link", "note", "job"]
ImportTarget = Literal["job", "event", "bank"]
ImportStatus = Literal["uploading", "reading", "mapping", "validating", "ready", "importing",
                       "done", "failed"]


class ImportIn(BaseModel):
    """Start an import: the file the browser is about to upload and where its rows go. For an
    event, job_id picks one of its jobs for every row; without it the sheet needs a Job
    column."""

    target: ImportTarget
    job_id: UUID | None = None
    event_id: UUID | None = None
    file: UploadIn

    @model_validator(mode="after")
    def _target(self) -> "ImportIn":
        ok = {"job": self.job_id is not None and self.event_id is None,
              "event": self.event_id is not None,
              "bank": self.job_id is None and self.event_id is None}[self.target]
        if not ok:
            raise ValueError("job needs job_id; event needs event_id; bank takes neither")
        return self


class ImportStarted(BaseModel):
    import_id: UUID
    upload_url: str  # signed PUT, valid 15 minutes


class MappingIn(BaseModel):
    """One field (or None: ignore the column) per sheet column, in header order."""
    mapping: list[ImportField | None] = Field(max_length=200)


class RowError(BaseModel):
    row: int  # the sheet's row number (the header is row 1)
    field: ImportField | Literal["row"]
    code: str  # required, invalid, unknown_job, ambiguous_job, job_closed, too_many_rows


class ImportJob(BaseModel):
    id: UUID
    filename: str
    target: ImportTarget
    target_job_id: UUID | None
    target_event_id: UUID | None
    status: ImportStatus
    error: str | None  # unsupported_type, empty, unreadable, upload_missing, ...
    headers: list[str] | None
    mapping: list[ImportField | None] | None
    # A few rows to help mapping; only for a role with contacts.view (cells may hold contacts).
    samples: list[list[str]] | None
    total: int
    valid: int
    processed: int
    added: int
    duplicates: int
    pending_duplicates: int
    failed: int
    row_errors: list[RowError]  # the first 200
    has_error_file: bool
    created_at: datetime


class SheetValues(BaseModel):
    """A person's details as the sheet has them, or as the workspace has them now. Email and
    phone are None unless the viewer may see contacts."""
    full_name: str | None
    current_title: str | None
    current_company: str | None
    location: Place | None
    experience_years: float | None
    email: str | None
    phone: str | None
    links: list[str]


class ImportDuplicate(BaseModel):
    id: UUID
    row: int
    status: Literal["pending", "approved", "skipped"]
    reason: Literal["email", "phone", "link", "name"]
    job_id: UUID | None
    job_title: str | None
    candidate_id: UUID
    sheet: SheetValues
    existing: SheetValues


class DecisionIn(BaseModel):
    """Rows to decide; empty with all=true means every pending row of the import."""
    ids: list[UUID] = Field(default=[], max_length=500)
    all: bool = False


# --- Talent bank (PRD §8.5) -----------------------------------------------------------------

class BankQuery(BaseModel):
    filter: BankFilter = BankFilter()
    offset: int = Field(0, ge=0, le=10_000)


class TeamRef(BaseModel):
    id: UUID
    name: str


class BankOptions(BaseModel):
    tags: list[TagCount]
    pools: list[Pool]
    teams: list[TeamRef]  # teams the member is in, to share a saved search with
    ai: bool  # an AI provider is set, so the sentence filter can run
    can_export: bool
    can_edit: bool  # tag and add to jobs


class BankSelection(BaseModel):
    """Candidates picked in the list, or every one matching a filter (up to a cap)."""
    ids: list[UUID] = Field([], max_length=500)
    filter: BankFilter | None = None


class TagsIn(BankSelection):
    add: list[str] = Field([], max_length=10)
    remove: list[UUID] = Field([], max_length=10)


class AddToJobIn(BankSelection):
    job_id: UUID


class AddToJobOut(BaseModel):
    entry_ids: list[UUID]
    added: int
    already: int  # already in that job
    clashed: int  # of those added, how many are active in someone else's job (PRD §6.8)


class UndoAddIn(BaseModel):
    entry_ids: list[UUID] = Field(max_length=500)


class ParseIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)


class ParsedFilter(BaseModel):
    """The sentence as filters, with labels for the chips; the user checks before applying."""
    filter: BankFilter
    skills: list[Skill]
    locations: list[Place]
    ignored: list[str]  # parts that aren't filters (personal traits are always among them)
    unmatched: list[str]  # skills or places the taxonomy doesn't know


class SavedSearch(BaseModel):
    """A saved talent bank search, with labels for its chips and, when its alert is on, how
    many matching candidates were added since its owner last opened it."""
    id: UUID
    name: str
    filter: BankFilter
    skills: list[Skill]
    locations: list[Place]
    alert_enabled: bool
    shared_team_id: UUID | None
    mine: bool
    owner_name: str
    new_count: int | None  # None: alert off, or someone else's search


class SavedSearchIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    filter: BankFilter
    alert_enabled: bool = False
    shared_team_id: UUID | None = None


class SavedSearchUpdate(BaseModel):
    """Only the fields sent change."""
    name: str | None = Field(default=None, min_length=1, max_length=80)
    filter: BankFilter | None = None
    alert_enabled: bool | None = None
    shared_team_id: UUID | None = None


class Alerts(BaseModel):
    new: int  # across the member's saved searches with alerts on


class PoolIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class PoolChange(BaseModel):
    candidate_ids: list[UUID]  # newly added or removed, for undo
    already: int = 0  # already in the pool


class PoolRemoveIn(BaseModel):
    ids: list[UUID] = Field(max_length=500)
