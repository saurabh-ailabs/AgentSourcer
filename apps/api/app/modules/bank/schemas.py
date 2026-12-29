from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.modules.taxonomy.schemas import Place

Origin = Literal["manual", "resume", "excel", "sourcing", "bank", "careers", "job_board",
                 "referral", "api", "ats_import"]
LinkKind = Literal["linkedin", "github", "stackoverflow", "orcid", "website", "portfolio",
                   "other"]
Reason = Literal["email", "phone", "link", "name"]  # how a possible duplicate matched


class CandidateIn(BaseModel):
    """What a recruiter types to add someone by hand (PRD §6.4)."""

    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30, pattern=r"^\+?[0-9 ()\-.]{6,30}$")
    current_title: str | None = Field(default=None, max_length=200)
    current_company: str | None = Field(default=None, max_length=200)
    location_id: int | None = None
    experience_years: float | None = Field(default=None, ge=0, le=70)
    links: list[str] = Field(default=[], max_length=10)

    @field_validator("full_name", "current_title", "current_company", "phone", mode="before")
    @classmethod
    def _strip(cls, v: object) -> object:
        return (v.strip() or None) if isinstance(v, str) else v

    @field_validator("links")
    @classmethod
    def _urls(cls, v: list[str]) -> list[str]:
        out = [u.strip() for u in v if u.strip()]
        if any(len(u) > 500 or " " in u or "." not in u for u in out):
            raise ValueError("invalid_link")
        return out


class Duplicate(BaseModel):
    candidate_id: UUID
    full_name: str
    current_title: str | None
    current_company: str | None
    reason: Reason


class CandidateCard(BaseModel):
    """A candidate in a list: no contacts."""

    id: UUID
    full_name: str
    current_title: str | None
    current_company: str | None
    location: Place | None
    total_experience_months: int | None


class Contact(BaseModel):
    kind: Literal["email", "phone"]
    value: str


class Link(BaseModel):
    kind: LinkKind
    url: str


class Candidate(CandidateCard):
    owner_id: UUID
    origin: Origin
    created_at: datetime
    # None: hidden (no contacts.view, or not in any pipeline yet); has_contact still says
    # whether there is something to show.
    contacts: list[Contact] | None
    has_contact: bool
    links: list[Link]
