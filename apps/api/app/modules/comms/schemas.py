import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, EmailStr, Field, model_validator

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
    calendar: bool  # False: connected before interviews existed; connect again to add it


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


# --- Interviews ----------------------------------------------------------------------------

MeetingKind = Literal["google_meet", "teams", "link", "in_person", "phone"]
InterviewBlock = Literal["no_permission", "not_in_pipeline", "no_mailbox", "mailbox_expired",
                         "no_calendar"]


class InterviewIn(BaseModel):
    """job_id is fixed once booked (a change of job is ignored when rescheduling)."""

    job_id: UUID
    title: str = Field(min_length=1, max_length=200)
    starts_at: AwareDatetime
    duration_minutes: int = Field(ge=15, le=480)
    interviewer_ids: list[UUID] = Field(default_factory=list, max_length=20)
    meeting: MeetingKind
    location: str | None = Field(default=None, max_length=500)  # the link, place or number
    notes: str = Field(default="", max_length=5000)  # shown in the invitation
    invite_candidate: bool = True

    @model_validator(mode="after")
    def _needs_location(self) -> "InterviewIn":
        if self.meeting in ("link", "in_person") and not (self.location or "").strip():
            raise ValueError("location is required for this kind of meeting")
        if self.meeting == "link" and not (self.location or "").startswith("https://"):
            raise ValueError("the meeting link must start with https://")
        return self


class Person(BaseModel):
    id: UUID
    name: str


class Interview(BaseModel):
    id: UUID
    job_id: UUID
    job_title: str
    title: str
    starts_at: datetime
    ends_at: datetime
    interviewers: list[Person]
    organizer_name: str
    meeting: MeetingKind
    location_or_link: str | None
    notes: str
    invite_candidate: bool
    status: Literal["scheduled", "completed", "cancelled", "no_show"]
    on_calendar: bool  # False: booked here only (the calendar call failed or was skipped)
    can_edit: bool


class InterviewContext(BaseModel):
    interviews: list[Interview]
    can_schedule: bool
    reason: InterviewBlock | None
    meetings: list[MeetingKind]  # what this member can pick
    candidate_email: bool  # an address to invite (and not on the block list)


class AvailabilityIn(BaseModel):
    starts_at: AwareDatetime
    duration_minutes: int = Field(ge=15, le=480)
    interviewer_ids: list[UUID] = Field(max_length=20)
    exclude: UUID | None = None  # the interview being moved


class Availability(BaseModel):
    busy: list[UUID]  # interviewers with another interview here, or busy on their calendar
    calendar_checked: bool  # False: only interviews booked in this app were checked


class InterviewOutcome(BaseModel):
    status: Literal["completed", "no_show"]


# --- Candidate portal (PRD §15) --------------------------------------------------------------

class PortalSlotsIn(BaseModel):
    """Times offered for the candidate to pick from; the one they pick books like any
    interview, on the inviter's calendar."""

    times: list[AwareDatetime] = Field(min_length=1, max_length=6)
    duration_minutes: int = Field(ge=15, le=480)
    interviewer_ids: list[UUID] = Field(default_factory=list, max_length=20)
    meeting: MeetingKind
    location: str | None = Field(default=None, max_length=500)
    notes: str = Field(default="", max_length=5000)

    @model_validator(mode="after")
    def _needs_location(self) -> "PortalSlotsIn":
        if self.meeting in ("link", "in_person") and not (self.location or "").strip():
            raise ValueError("location is required for this kind of meeting")
        if self.meeting == "link" and not (self.location or "").startswith("https://"):
            raise ValueError("the meeting link must start with https://")
        return self


class PortalInviteIn(BaseModel):
    job_id: UUID
    ask_details: bool = True
    assessment_name: str | None = Field(default=None, max_length=200)
    assessment_url: str | None = Field(default=None, max_length=1000, pattern=r"^https://\S+$")
    slots: PortalSlotsIn | None = None
    message: str = Field(default="", max_length=2000)  # a personal line in the email

    @model_validator(mode="after")
    def _something(self) -> "PortalInviteIn":
        if not (self.ask_details or self.assessment_url or self.slots):
            raise ValueError("pick at least one step")
        return self


class PortalInvite(BaseModel):
    """What the recruiter sees of an invite."""

    id: UUID
    job_id: UUID
    job_title: str
    sent_by_name: str
    created_at: datetime
    expires_at: datetime
    state: Literal["open", "completed", "expired", "revoked"]
    opened_at: datetime | None
    ask_details: bool
    details_at: datetime | None
    consent_version: str | None  # the notice text they agreed to (a hash)
    assessment_name: str | None
    assessment_url: str | None
    assessment_at: datetime | None
    slot_times: list[datetime]
    slot_minutes: int | None
    interview_id: UUID | None
    picked_at: datetime | None  # the booked interview's start
    can_revoke: bool


class PortalContext(BaseModel):
    invites: list[PortalInvite]
    can_invite: bool
    reason: SendBlock | None  # why an invite email can't go now
    meetings: list[MeetingKind]  # [] without a calendar: then times can't be offered


# What the candidate sees (no session: the link is the key).

class PublicSlot(BaseModel):
    id: UUID
    starts_at: datetime
    ends_at: datetime


class PublicBooked(BaseModel):
    starts_at: datetime
    ends_at: datetime
    meeting: MeetingKind
    where: str | None  # the join link, place or number


class PortalView(BaseModel):
    company: str
    job_title: str
    first_name: str
    expires_at: datetime
    state: Literal["open", "completed", "expired", "revoked"]
    privacy_notice_url: str | None
    ai_notice_text: str | None  # None: the web app shows its default notice
    details: "PublicDetails | None"  # None: not asked
    assessment: "PublicAssessment | None"
    interview: "PublicInterview | None"


class PublicDetails(BaseModel):
    done: bool
    full_name: str
    current_title: str | None
    current_company: str | None


class PublicAssessment(BaseModel):
    name: str
    url: str
    done: bool


class PublicInterview(BaseModel):
    meeting: MeetingKind
    minutes: int
    slots: list[PublicSlot]  # those still in the future
    booked: PublicBooked | None


class PortalDetailsIn(BaseModel):
    """Empty email or phone keeps what we have (we don't show them back on the page)."""

    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30, pattern=r"^\+?[0-9 ()\-.]{6,30}$")
    current_title: str | None = Field(default=None, max_length=200)
    current_company: str | None = Field(default=None, max_length=200)
    link: str | None = Field(default=None, max_length=500)
    consent: bool


class PortalSlotPick(BaseModel):
    slot_id: UUID


PortalView.model_rebuild()
