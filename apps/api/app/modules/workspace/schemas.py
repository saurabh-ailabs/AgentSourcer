from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.modules.taxonomy.schemas import Place, Skill

# DATA_MODEL A.1, A.2 and DESIGN_SYSTEM §2.5: fixed values, so dashboards work on any process.
StageType = Literal["sourced", "screening", "assessment", "interview", "offer", "hired",
                    "rejected", "custom"]
Category = Literal["not_started", "in_progress", "completed", "failed_dropped"]
StageColor = Literal["slate", "indigo", "teal", "sky", "violet", "pink", "orange", "lime"]
Visibility = Literal["tenant", "bu", "team", "private"]
# in_use: jobs use it; unused: no job yet; archived: kept, but new jobs can't pick it.
ProcessStatus = Literal["in_use", "unused", "archived"]
DetailField = Literal["name", "description", "sharing"]


class StatusIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    category: Category
    is_default: bool = False


class StageIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    type: StageType
    color: StageColor
    sla_days: int | None = Field(default=None, ge=1, le=365)
    statuses: list[StatusIn] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _one_default(self) -> "StageIn":
        if sum(s.is_default for s in self.statuses) != 1:
            raise ValueError("each stage needs exactly one default status")
        return self


class Sharing(BaseModel):
    visibility: Visibility
    bu_id: UUID | None = None
    team_id: UUID | None = None

    @model_validator(mode="after")
    def _target(self) -> "Sharing":
        if (self.visibility == "bu") != (self.bu_id is not None) or \
                (self.visibility == "team") != (self.team_id is not None):
            raise ValueError("bu_id goes with visibility bu, team_id with visibility team")
        return self


class ProcessIn(Sharing):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    stages: list[StageIn] = Field(min_length=1, max_length=30)


class Status(StatusIn):
    id: UUID


class Stage(StageIn):
    id: UUID
    statuses: list[Status]  # type: ignore[assignment]


class Process(BaseModel):
    id: UUID
    name: str
    description: str | None
    visibility: Visibility
    bu_id: UUID | None
    team_id: UUID | None
    owner_id: UUID
    version: int
    stages: list[Stage]
    can_edit: bool
    archived: bool
    status: ProcessStatus
    job_count: int
    updated_at: datetime


class StageChange(BaseModel):
    kind: Literal["added", "removed", "changed", "reordered"]
    stage: str | None = None  # None for "reordered"


class HistoryEntry(BaseModel):
    at: datetime
    actor_name: str
    action: Literal["created", "updated", "archived", "restored"]
    version: int | None  # set when this change made a new version
    fields: list[DetailField]
    changes: list[StageChange]  # stage changes against the version before


class Template(BaseModel):
    key: str
    name: str
    description: str
    stages: list[StageIn]


# --- Jobs (PRD §6.1) ------------------------------------------------------------------------
JobStatus = Literal["draft", "open", "on_hold", "closed_filled", "closed_cancelled"]
WorkMode = Literal["onsite", "hybrid", "remote"]
# What a change touched, for the job's activity (keys only: no values in the audit log).
JobField = Literal["title", "description", "experience", "work_mode", "locations", "openings",
                   "salary", "status", "target_date", "bu", "team", "owner", "hiring_managers",
                   "skills", "qualifications", "process", "instructions"]
Tag = Annotated[str, Field(min_length=1, max_length=120)]


class JobIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    title_id: UUID | None = None  # picked from the title list; otherwise matched by name
    description: str | None = Field(default=None, max_length=50_000)
    exp_min: float | None = Field(default=None, ge=0, le=60)
    exp_max: float | None = Field(default=None, ge=0, le=60)
    work_mode: WorkMode | None = None
    location_ids: list[int] = Field(default=[], max_length=20)
    openings: int = Field(default=1, ge=1, le=10_000)
    salary_min: float | None = Field(default=None, ge=0, le=9_999_999_999)
    salary_max: float | None = Field(default=None, ge=0, le=9_999_999_999)
    salary_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    status: JobStatus = "draft"
    target_date: date | None = None
    bu_id: UUID
    team_id: UUID | None = None
    owner_id: UUID | None = None  # defaults to the person creating it
    hiring_manager_ids: list[UUID] = Field(default=[], max_length=20)
    must_skill_ids: list[UUID] = Field(default=[], max_length=50)
    nice_skill_ids: list[UUID] = Field(default=[], max_length=50)
    education: list[Tag] = Field(default=[], max_length=20)
    certifications: list[Tag] = Field(default=[], max_length=20)
    process_id: UUID
    additional_instructions: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def _rules(self) -> "JobIn":
        if self.exp_min is not None and self.exp_max is not None and self.exp_max < self.exp_min:
            raise ValueError("exp_max must be at least exp_min")
        if (self.salary_min is not None and self.salary_max is not None
                and self.salary_max < self.salary_min):
            raise ValueError("salary_max must be at least salary_min")
        if (self.salary_min is not None or self.salary_max is not None) \
                and not self.salary_currency:
            raise ValueError("a salary needs a currency")
        if set(self.must_skill_ids) & set(self.nice_skill_ids):
            raise ValueError("a skill is either must-have or nice-to-have")
        # A draft can be saved half done; anything past draft needs what sourcing reads.
        if self.status != "draft" and (
                not (self.description or "").strip() or self.exp_min is None
                or self.exp_max is None or not self.location_ids or self.work_mode is None):
            raise ValueError("a job that isn't a draft needs a description, an experience range,"
                             " a location and a work mode")
        return self


class JobProcess(BaseModel):
    id: UUID
    name: str
    version: int  # the version this job runs on
    latest_version: int
    stages: list["Stage"]  # of the job's version, not the latest


class EventRef(BaseModel):
    id: UUID
    name: str


class Job(BaseModel):
    id: UUID
    title: str
    title_id: UUID | None
    description: str | None
    exp_min: float | None
    exp_max: float | None
    work_mode: WorkMode | None
    locations: list[Place]
    openings: int
    salary_visible: bool  # False without salary.view; the salary fields are then empty
    salary_min: float | None
    salary_max: float | None
    salary_currency: str | None
    status: JobStatus
    target_date: date | None
    bu_id: UUID
    team_id: UUID | None
    owner_id: UUID
    hiring_manager_ids: list[UUID]
    must_skills: list[Skill]
    nice_skills: list[Skill]
    education: list[str]
    certifications: list[str]
    process: JobProcess
    events: list[EventRef]  # the ones this member can see
    additional_instructions: str | None
    can_edit: bool
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


class JobHistoryEntry(BaseModel):
    at: datetime
    actor_name: str
    action: Literal["created", "updated"]
    fields: list[JobField]
    status: JobStatus | None  # the new status, when it changed


# --- Events (PRD §6.2) ----------------------------------------------------------------------
EventType = Literal["hiring_drive", "campus", "location", "project", "custom"]
EventStatus = Literal["planned", "active", "closed"]
EventField = Literal["name", "description", "type", "dates", "locations", "units", "owner",
                     "team", "process", "status"]


class EventIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    type: EventType
    status: EventStatus = "planned"
    start_date: date | None = None
    end_date: date | None = None
    location_ids: list[int] = Field(default=[], max_length=20)
    bu_ids: list[UUID] = Field(default=[], max_length=20)
    owner_id: UUID | None = None  # defaults to the person creating it
    team_id: UUID | None = None
    default_process_id: UUID | None = None  # given to new jobs created inside the event

    @model_validator(mode="after")
    def _dates(self) -> "EventIn":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class Event(BaseModel):
    id: UUID
    name: str
    description: str | None
    type: EventType
    status: EventStatus
    start_date: date | None
    end_date: date | None
    locations: list[Place]
    bu_ids: list[UUID]
    owner_id: UUID
    team_id: UUID | None
    default_process_id: UUID | None
    job_count: int  # every job in it, including ones this member can't see
    can_edit: bool
    updated_at: datetime


class EventJobIn(BaseModel):
    job_id: UUID


class EventHistoryEntry(BaseModel):
    at: datetime
    actor_name: str
    action: Literal["created", "updated", "job_added", "job_removed"]
    fields: list[EventField]
    job_title: str | None  # for job_added/removed, when the member can still see the job


# --- Pipelines (PRD §6.3–§6.4; DATA_MODEL §6.4) --------------------------------------------

Outcome = Literal["active", "hired", "rejected", "withdrawn"]
Source = Literal["manual", "resume", "excel", "bank", "sourcing", "careers", "job_board",
                 "referral", "api", "ats_import"]


class PipelineEntry(BaseModel):
    id: UUID
    job_id: UUID
    candidate_id: UUID
    stage_id: UUID
    status_id: UUID
    outcome: Outcome
    source: Source
    added_at: datetime
    stage_entered_at: datetime


class MoveIn(BaseModel):
    stage_id: UUID
    status_id: UUID | None = None  # None: the stage's default status


class CandidateEntry(BaseModel):
    """One of a candidate's jobs, for their profile page."""

    id: UUID
    job_id: UUID
    job_title: str
    stage_name: str
    stage_color: StageColor
    status_name: str
    outcome: Outcome
    added_at: datetime


class Clash(BaseModel):
    """Another job a candidate is active in, and who runs it (PRD §6.8)."""

    job_id: UUID
    job_title: str
    stage_name: str
    owner_name: str


class NoteIn(BaseModel):
    body: Annotated[str, Field(min_length=1, max_length=5000)]

    @model_validator(mode="after")
    def _trim(self) -> "NoteIn":
        self.body = self.body.strip()
        if not self.body:
            raise ValueError("empty")
        return self


class Note(BaseModel):
    id: UUID
    author_id: UUID
    author_name: str
    body: str
    created_at: datetime


class SavedView(BaseModel):
    """A saved filter set (PRD §6.6): the owner's, or shared with a team they're in."""
    id: UUID
    owner_id: UUID
    scope: Literal["job", "event", "bank", "dashboard"]
    name: str
    filters: dict[str, Any]
    shared_team_id: UUID | None
    alert_enabled: bool
    seen_at: datetime
    created_at: datetime


class JobBasics(BaseModel):
    """What anyone may know about a job (its public careers page): no pay, people or process."""
    id: UUID
    title: str
    description: str | None
    exp_min: float | None
    exp_max: float | None
    work_mode: WorkMode | None
    locations: list[Place]
    status: JobStatus
    owner_id: UUID
    updated_at: datetime


class EntryHistory(BaseModel):
    """One pipeline entry and the stages it went through, for dashboards (PRD §11)."""
    id: UUID
    candidate_id: UUID
    source: Source
    outcome: Literal["active", "hired", "rejected", "withdrawn"]
    added_at: datetime
    stage_id: UUID
    stage_entered_at: datetime
    moves: list[tuple[UUID, datetime]]  # (to stage, when), oldest first; the first is the add


class MyJob(BaseModel):
    id: UUID
    title: str
    status: JobStatus
    active: int  # candidates still in play
    new_this_week: int
    overdue: int  # past a stage's time limit


class DueEntry(BaseModel):
    """A candidate in one of my jobs at or near a stage's time limit."""
    job_id: UUID
    job_title: str
    candidate_id: UUID
    stage_name: str
    due_at: datetime
    overdue: bool


class MyEvent(BaseModel):
    id: UUID
    name: str
    status: Literal["planned", "active", "closed"]
    start_date: date | None
    end_date: date | None
    jobs: int


class ScopedJob(BaseModel):
    """A job counted in the workspace dashboard."""
    id: UUID
    title: str
    status: JobStatus
    owner_id: UUID
    openings: int
    created_at: datetime
    closed_at: datetime | None
    bu_id: UUID
    place_ids: list[int]  # the job's places, in order


class PipelineMove(BaseModel):
    """One stage move (the first is the add), with the stage's type, for dashboards."""
    entry_id: UUID
    job_id: UUID
    candidate_id: UUID
    source: Source
    outcome: Literal["active", "hired", "rejected", "withdrawn"]
    added_at: datetime
    to_type: str
    moved_at: datetime
    moved_by: UUID | None
    is_add: bool


class Health(BaseModel):
    active: int
    overdue: int


class StageLoad(BaseModel):
    job_id: UUID
    type: str
    active: int
    overdue: int
