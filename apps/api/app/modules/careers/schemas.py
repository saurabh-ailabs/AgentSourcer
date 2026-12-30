"""Careers page schemas (PRD §6.7, DATA_MODEL §9)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.modules.taxonomy.schemas import Place

WorkMode = Literal["onsite", "hybrid", "remote"]
ThemeKey = Literal["indigo", "ocean", "violet", "graphite", "plum"]


class Question(BaseModel):
    """An extra question on a job's apply form; the answer is free text."""
    id: str = Field(pattern=r"^[a-z0-9]{1,12}$")
    label: str = Field(min_length=1, max_length=300)
    required: bool = False


# --- Staff side --------------------------------------------------------------------------

class CareersSettings(BaseModel):
    published: bool
    privacy_notice_url: str | None
    ai_notice_text: str | None  # None: the default notice
    path: str  # /careers/<slug>: the web app's address for the page
    turnstile: bool  # the bot check is on (platform keys set)


class CareersSettingsIn(BaseModel):
    published: bool
    privacy_notice_url: str | None = Field(None, max_length=500, pattern=r"^https?://\S+$")
    ai_notice_text: str | None = Field(None, max_length=1000)

    @model_validator(mode="after")
    def _notice_first(self) -> "CareersSettingsIn":
        # The consent box links to it (PRD §6.7): no page without one.
        if self.published and not self.privacy_notice_url:
            raise ValueError("privacy_notice_required")
        return self


class Posting(BaseModel):
    """A job on the careers page. path is set once the job has been made public."""
    is_public: bool
    questions: list[Question]
    path: str | None  # /careers/<slug>/<job-slug>
    page_published: bool  # the workspace's careers page is on
    job_open: bool  # only open jobs are listed


class PostingIn(BaseModel):
    is_public: bool
    questions: list[Question] = Field(default=[], max_length=5)

    @model_validator(mode="after")
    def _unique(self) -> "PostingIn":
        if len({q.id for q in self.questions}) != len(self.questions):
            raise ValueError("question ids must be unique")
        return self


class ReferralLink(BaseModel):
    path: str  # /careers/<slug>/<job-slug>?ref=<token>; share it, applicants arrive tagged


class Answer(BaseModel):
    question: str
    answer: str


class ApplicationView(BaseModel):
    """An application as staff see it on the candidate's page."""
    id: UUID
    job_id: UUID
    job_title: str
    source: Literal["careers", "job_board", "referral"]
    referrer_name: str | None
    answers: list[Answer]
    created_at: datetime


class ApplicationRecord(BaseModel):
    """An application as stored, for a subject access export (PRD §9.5)."""
    job_id: UUID
    source: Literal["careers", "job_board", "referral"]
    answers: list[Answer]
    consent_version: str
    consented_at: datetime
    created_at: datetime


# --- Public side (no sign-in) -------------------------------------------------------------

class PublicJob(BaseModel):
    slug: str
    title: str
    locations: list[Place]
    work_mode: WorkMode | None
    exp_min: float | None
    exp_max: float | None
    published_at: datetime | None


class PublicPage(BaseModel):
    name: str
    theme_key: ThemeKey | None
    jobs: list[PublicJob]


class PublicJobDetail(PublicJob):
    company: str
    theme_key: ThemeKey | None
    description: str | None
    questions: list[Question]
    privacy_notice_url: str
    ai_notice_text: str | None  # None: the web app shows its default notice
    turnstile_site_key: str | None
    referred: bool  # the ref token in the link was valid


class ApplyIn(BaseModel):
    """The apply form's fields (the resume comes as a file next to them)."""
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = Field(None, max_length=40)
    answers: dict[str, str] = Field(default={}, max_length=5)
    consent: bool
    ref: str | None = Field(None, max_length=64)
    website: str = Field("", max_length=200)  # honeypot: hidden from people, bots fill it
    turnstile_token: str | None = Field(None, max_length=4096)
