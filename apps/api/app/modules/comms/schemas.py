import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

Provider = Literal["google", "microsoft", "test"]
# What a template or email may fill in: {{first_name}} and so on.
MERGE_FIELDS = ("first_name", "full_name", "job_title", "company_name", "sender_name")
FIELD = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def _known_fields(v: str) -> str:
    unknown = set(FIELD.findall(v)) - set(MERGE_FIELDS)
    if unknown:
        raise ValueError(f"unknown merge field: {', '.join(sorted(unknown))}")
    return v


Subject = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_known_fields)]
Body = Annotated[str, Field(min_length=1, max_length=20000), AfterValidator(_known_fields)]


class Mailbox(BaseModel):
    provider: Provider
    email: str
    status: Literal["active", "expired", "revoked"]


class MailboxStatus(BaseModel):
    mailbox: Mailbox | None  # None: never connected, or disconnected
    providers: list[Provider]  # the ones this deployment can connect


class ConnectUrl(BaseModel):
    url: str


class EmailTemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    subject: Subject
    body: Body
    visibility: Literal["tenant", "private"] = "private"


class EmailTemplate(EmailTemplateIn):
    id: UUID
    owner_name: str
    can_edit: bool
    updated_at: datetime


class StepIn(BaseModel):
    template_id: UUID
    delay_days: int = Field(ge=0, le=90)  # after the previous step (the first: after enrolling)


class Step(StepIn):
    position: int
    template_name: str


class SequenceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    active: bool = True
    steps: list[StepIn] = Field(min_length=1, max_length=10)


class Sequence(BaseModel):
    id: UUID
    name: str
    active: bool
    owner_name: str
    can_edit: bool
    steps: list[Step]
    running: int  # candidates in it now


class Message(BaseModel):
    id: UUID
    direction: Literal["outbound", "inbound"]
    status: Literal["queued", "sent", "failed", "received"]
    subject: str | None
    body_preview: str | None
    at: datetime
    sender_name: str | None  # outbound: the recruiter
    job_id: UUID | None
    job_title: str | None
    sequence_name: str | None


class Enrollment(BaseModel):
    id: UUID
    sequence_id: UUID
    sequence_name: str
    status: Literal["active", "completed", "stopped_reply", "stopped_manual", "failed"]
    next_step_position: int | None
    steps: int
    next_send_at: datetime | None
    enrolled_by_name: str
    job_title: str | None
    created_at: datetime


class RecentContact(BaseModel):
    by_name: str
    at: datetime
    mine: bool


SendBlock = Literal["no_permission", "not_in_pipeline", "no_mailbox", "mailbox_expired",
                    "no_email", "suppressed", "recently_contacted"]


class EmailContext(BaseModel):
    """The candidate's emails, and whether the member can write to them now."""
    messages: list[Message]
    enrollments: list[Enrollment]
    can_send: bool
    reason: SendBlock | None
    recent: RecentContact | None  # the last email anyone here sent them
    rule: Literal["warn", "block"]
    block_days: int


class EmailDraftIn(BaseModel):
    template_id: UUID
    job_id: UUID | None = None


class EmailDraft(BaseModel):
    subject: str
    body: str


class EmailIn(BaseModel):
    subject: Subject
    body: Body
    job_id: UUID | None = None


class EnrollIn(BaseModel):
    sequence_id: UUID
    job_id: UUID | None = None


class ContactRule(BaseModel):
    """PRD §6.8: warn, or block outreach for `days` after someone else's last email."""
    rule: Literal["warn", "block"]
    days: int = Field(ge=1, le=365)
