from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.modules.bank.schemas import BankGrowth
from app.modules.sourcing.schemas import Run, RunStats
from app.modules.workspace.schemas import DueEntry, Health, JobStatus, MyEvent, MyJob, Source

# --- Job dashboard (PRD §11.1) -------------------------------------------------------------


class FunnelStage(BaseModel):
    stage_id: UUID
    name: str
    type: str
    reached: int  # got at least this far
    now: int  # in this stage today (active)
    dropped: int  # rejected or withdrew having got this far and no further
    conversion: float | None  # reached / reached at the stage before; None for the first


class StageTime(BaseModel):
    stage_id: UUID
    name: str
    avg_days: float | None  # over finished stays (moved on); None with none yet
    median_days: float | None
    stays: int
    sla_days: int | None
    breaches: int  # active now and past the time limit


class SourceRow(BaseModel):
    source: Source
    added: int
    advanced: int  # moved past the first stage
    hired: int


class Openings(BaseModel):
    status: JobStatus
    openings: int
    hired: int
    days_open: int


class JobDashboard(BaseModel):
    total: int  # candidates added in the range
    funnel: list[FunnelStage]
    times: list[StageTime]
    sources: list[SourceRow]
    sourcing: RunStats
    openings: Openings
    scores: list[int]  # how many candidates scored 0–9, 10–19, … 90–100 (10 buckets)


# --- Home, "My work" (PRD §11.5) ----------------------------------------------------------


class DueCandidate(DueEntry):
    candidate_name: str


class MyRun(Run):
    job_title: str


class MyWork(BaseModel):
    jobs: list[MyJob]
    due: list[DueCandidate]
    runs: list[MyRun]
    events: list[MyEvent]
    can_create_job: bool
    generated_at: datetime


# --- Workspace and leadership dashboard (PRD §11.3) ----------------------------------------


class MemberActivity(BaseModel):
    user_id: UUID
    name: str
    added: int  # candidates put into a pipeline
    moved: int  # stage moves
    hired: int  # moves into a hired stage


class SourceHires(BaseModel):
    source: Source
    hired: int


class WorkspaceDashboard(BaseModel):
    """Jobs the member can see, narrowed by the filters; times and counts in the range."""
    open_jobs: int
    on_hold_jobs: int
    filled_jobs: int  # closed as filled in the range
    time_to_fill_days: float | None  # job opened → closed as filled
    hires: int
    time_to_hire_days: float | None  # added to the job → moved to a hired stage
    offers: int  # reached an offer stage in the range
    offer_acceptance: float | None  # hired / (hired + dropped after an offer)
    health: Health
    people: list[MemberActivity]
    hires_by_source: list[SourceHires]
    sourcing: RunStats
    bank: BankGrowth
