from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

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
