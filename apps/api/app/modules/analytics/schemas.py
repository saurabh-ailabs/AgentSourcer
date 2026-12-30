from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.modules.sourcing.schemas import Run, RunStats
from app.modules.workspace.schemas import DueEntry, JobStatus, MyEvent, MyJob, Source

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
