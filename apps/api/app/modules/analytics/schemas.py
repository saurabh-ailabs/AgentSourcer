from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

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


class Kpis(BaseModel):
    """The period's headline numbers; the same for the period before, to compare."""
    filled_jobs: int  # closed as filled in the range
    time_to_fill_days: float | None  # job opened → closed as filled
    hires: int
    time_to_hire_days: float | None  # added to the job → moved to a hired stage
    offers: int  # reached an offer stage in the range
    offer_acceptance: float | None  # hired / (hired + dropped after an offer)


Unit = Literal["day", "week", "month"]


class TrendPoint(BaseModel):
    start: datetime  # the day, week (Monday) or month the counts are for, UTC
    added: int  # candidates put into a pipeline
    offers: int
    hires: int


class TypeStep(BaseModel):
    """One step of the funnel across jobs, by stage type (works for every process)."""
    type: str
    reached: int  # got at least this far
    conversion: float | None  # reached / reached at the step before; None for the first


class WaitCell(BaseModel):
    type: str
    avg_days: float | None  # finished stays that ended in the range
    active: int  # in a stage of this type today
    overdue: int  # of those, past the stage's time limit


class JobRow(BaseModel):
    """A job (not a draft): jobs that need attention, the waits heatmap, the job comparison."""
    job_id: UUID
    title: str
    status: JobStatus
    days_open: int  # until closed, else until now
    openings: int
    added: int  # all time
    hired: int  # all time
    active: int
    overdue: int
    waits: list[WaitCell]


class Breakdown(BaseModel):
    """Jobs grouped by a place or a business unit (a job in two places counts in both)."""
    id: str
    name: str
    jobs: int
    active: int
    hired: int  # all time


class BankPoint(BaseModel):
    start: datetime
    added: int
    total: int  # held at the end of the bucket


class WorkspaceDashboard(Kpis):
    """Jobs the member can see, narrowed by the filters; times and counts in the range."""
    open_jobs: int
    on_hold_jobs: int
    previous: Kpis | None  # the same length of time just before; None for all time
    health: Health
    unit: Unit
    trend: list[TrendPoint]
    funnel: list[TypeStep]
    sources: list[SourceRow]  # candidates added in the range, by where they came from
    scores: list[int]  # match scores of candidates added in the range, 10 buckets
    jobs: list[JobRow]  # every job but drafts, most overdue first
    places: list[Breakdown]
    units: list[Breakdown]
    due: list[DueCandidate]  # at or near a stage's time limit, soonest first
    people: list[MemberActivity]
    sourcing: RunStats
    bank: BankGrowth
    bank_trend: list[BankPoint]


# --- Saved dashboard layouts --------------------------------------------------------------

WidgetId = Literal["kpis", "funnel", "trend", "sources", "conversion", "scores", "waits",
                   "team", "jobs", "bank", "sourcing", "compare", "where", "due"]
Size = Literal["s", "m", "l", "xl"]  # a third, a half, two thirds, or the full width


class Widget(BaseModel):
    id: WidgetId
    size: Size


class LayoutIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    widgets: list[Widget] = Field(min_length=1, max_length=20)
    shared_team_id: UUID | None = None


class LayoutUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    widgets: list[Widget] | None = Field(default=None, min_length=1, max_length=20)
    shared_team_id: UUID | None = None


class Layout(BaseModel):
    id: UUID
    name: str
    widgets: list[Widget]
    shared_team_id: UUID | None
    mine: bool  # only the owner changes it; the team sees it read-only
