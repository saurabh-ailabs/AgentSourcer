from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

# DATA_MODEL A.5. "mention" waits for @mentions in notes.
NotificationType = Literal["run_finished", "import_finished", "mention", "candidate_moved",
                           "sla_breached", "quota_80", "quota_100", "new_applicant",
                           "candidate_clash", "candidate_replied", "portal_step"]
TYPES: tuple[NotificationType, ...] = ("run_finished", "import_finished", "candidate_moved",
                                       "sla_breached", "quota_80", "quota_100",
                                       "new_applicant", "candidate_clash", "candidate_replied",
                                       "portal_step")


class Notification(BaseModel):
    """One bell item. The web builds the sentence and the link from the type and these."""

    id: UUID
    type: NotificationType
    created_at: datetime
    read: bool
    job_id: UUID | None = None
    job_title: str | None = None
    candidate_id: UUID | None = None
    candidate_name: str | None = None  # None: removed since
    actor_name: str | None = None
    stage_name: str | None = None
    run_id: UUID | None = None
    import_id: UUID | None = None
    kind: str | None = None  # import_finished: excel or resume
    status: str | None = None  # finished, failed, needs_review
    count: int | None = None  # results found, other jobs, percent used


class Inbox(BaseModel):
    unread: int
    items: list[Notification]


class ReadIn(BaseModel):
    ids: list[UUID] = Field(default=[], max_length=100)
    all: bool = False


class Choice(BaseModel):
    type: NotificationType
    in_app: bool
    email: bool


class Preferences(BaseModel):
    choices: list[Choice]
    email_digest: bool
    defaults: list[Choice] | None  # the workspace's, for whoever may change them


class PreferencesIn(BaseModel):
    choices: list[Choice] = Field(max_length=20)
    email_digest: bool


class DefaultsIn(BaseModel):
    choices: list[Choice] = Field(max_length=20)
