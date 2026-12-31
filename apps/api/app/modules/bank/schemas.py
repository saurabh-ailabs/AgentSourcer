from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.modules.taxonomy.schemas import Place

Origin = Literal["manual", "resume", "excel", "sourcing", "bank", "careers", "job_board",
                 "referral", "api", "ats_import"]
LinkKind = Literal["linkedin", "github", "stackoverflow", "orcid", "website", "portfolio",
                   "other"]
Reason = Literal["email", "phone", "link", "name"]  # how a possible duplicate matched
# Fields a duplicate rule can require to match. "name" is a similar name, the rest are exact.
RuleField = Literal["email", "phone", "link", "name", "company", "location"]
ChangeField = Literal["full_name", "current_title", "current_company", "location", "experience",
                      "email", "phone", "link"]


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


class DuplicateRules(BaseModel):
    """The workspace's rules (PRD §6.4): a record is a duplicate when every field of any one
    rule matches. Each rule needs a field that identifies a person (email, phone, link or
    name): "same company" alone would match everyone there."""

    rules: list[list[RuleField]] = Field(min_length=1, max_length=10)

    @field_validator("rules")
    @classmethod
    def _rules(cls, v: list[list[RuleField]]) -> list[list[RuleField]]:
        out: list[list[RuleField]] = []
        for r in v:
            fields = list(dict.fromkeys(r))
            if not set(fields) & {"email", "phone", "link", "name"}:
                raise ValueError("rule_needs_identity")
            if sorted(fields) not in [sorted(x) for x in out]:
                out.append(fields)
        return out


class Change(BaseModel):
    """One field an update replaced. Email and phone values are None unless the viewer may
    see contacts (hidden then says there was a value)."""

    field: ChangeField
    old_value: str | None
    new_value: str | None
    hidden: bool
    source: Literal["excel", "manual", "resume", "portal"]
    changed_by: UUID
    changed_by_name: str
    changed_at: datetime
    reverted: bool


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


class ExperienceRow(BaseModel):
    company_name: str
    title: str
    start_date: date | None
    end_date: date | None
    is_current: bool


class EducationRow(BaseModel):
    institution: str
    degree: str | None
    field: str | None
    start_year: int | None
    end_year: int | None


class SkillRow(BaseModel):
    skill_id: UUID
    label: str  # the taxonomy's name
    raw_label: str  # as written in the resume
    evidence: str | None  # an exact quote from the resume, checked before it is stored


class History(BaseModel):
    """Work history from a resume: shown on the profile, scored later by sourcing."""
    experiences: list[ExperienceRow] = []
    educations: list[EducationRow] = []
    skills: list[SkillRow] = []


class ResumeFile(BaseModel):
    file_id: UUID
    filename: str
    version: int
    created_at: datetime


class SourceRecord(BaseModel):
    """Where a sourced profile came from (PRD §9.5: source and legal basis on the profile)."""
    connector_key: str
    url: str | None
    fetched_at: datetime


class Candidate(CandidateCard):
    owner_id: UUID
    origin: Origin
    created_at: datetime
    # None: hidden (no contacts.view, or not in any pipeline yet); has_contact still says
    # whether there is something to show.
    contacts: list[Contact] | None
    has_contact: bool
    links: list[Link]
    history: History
    resumes: list[ResumeFile]  # newest first
    changes: list[Change]  # newest first
    sources: list[SourceRecord] = []


# --- Talent bank search (PRD §8.5, §6.6) ---------------------------------------------------

class BankFilter(BaseModel):
    """The talent bank's filters. Empty = no limit. Lists inside one filter are OR, except
    skills, whose mode says whether a candidate needs all or any of them."""

    # q: every word must appear in name, title, company or a skill.
    q: str = Field(default="", max_length=200)
    skill_ids: list[UUID] = Field(default=[], max_length=20)
    skills_mode: Literal["all", "any"] = "all"
    location_ids: list[int] = Field(default=[], max_length=20)
    experience_min: float | None = Field(default=None, ge=0, le=70)
    experience_max: float | None = Field(default=None, ge=0, le=70)
    company: str = Field(default="", max_length=200)
    origins: list[Origin] = Field(default=[], max_length=10)
    tag_ids: list[UUID] = Field(default=[], max_length=20)
    pool_ids: list[UUID] = Field(default=[], max_length=20)
    owner_id: UUID | None = None
    added_from: date | None = None
    added_to: date | None = None


class Tag(BaseModel):
    id: UUID
    name: str


class TagCount(Tag):
    count: int


class BankRow(CandidateCard):
    origin: Origin
    owner_name: str
    added_at: datetime
    tags: list[Tag]


class BankPage(BaseModel):
    total: int
    rows: list[BankRow]


class TagPair(BaseModel):
    candidate_id: UUID
    tag_id: UUID


class TagChange(BaseModel):
    """What a bulk tag action did, so it can be undone exactly."""

    added: list[TagPair]
    removed: list[TagPair]


class Pool(BaseModel):
    id: UUID
    name: str
    count: int  # candidates in it (all of them, also ones outside the member's reach)
    owner_name: str
    created_at: datetime


# --- What sourcing reads (bank.pool) ------------------------------------------------------

class PoolSkill(BaseModel):
    skill_id: UUID
    label: str
    evidence: str | None


class PoolExperience(BaseModel):
    title: str
    company: str
    start: date | None
    end: date | None
    is_current: bool
    description: str | None


class PoolEducation(BaseModel):
    degree: str | None
    field: str | None


class PoolProfile(BaseModel):
    """A bank profile as sourcing scores it. full_name is only for taking the name out of
    free text (bank.pool.scrub); it never leaves the scorer."""
    profile_id: UUID
    candidate_id: UUID | None  # None: in the common bank, not yet in this workspace
    notice_days: int | None
    full_name: str
    headline: str | None
    current_title: str | None
    current_company: str | None
    place_id: int | None
    country_code: str | None
    months: int | None
    skills: list[PoolSkill]
    experiences: list[PoolExperience]
    education: list[PoolEducation]
    updated_at: datetime


class ExternalSkill(BaseModel):
    skill_id: UUID  # a brief skill the source showed evidence for
    label: str
    evidence: str


class ExternalProfile(BaseModel):
    """A person found on a public source, already mapped to the bank's shape (§4.2).
    Public profile data only: no contact details (see connectors' licence notes)."""
    connector_key: str
    external_id: str
    url: str  # the profile page; the dedupe key (§6)
    full_name: str
    headline: str | None = None
    current_title: str | None = None
    current_company: str | None = None
    place_id: int | None = None
    country_code: str | None = None
    skills: list[ExternalSkill] = []
    links: list[str] = []  # other public pages (a website)
    raw: dict[str, Any] = {}  # the fields kept from the source, for provenance
    can_share: bool = False  # the source's licence allows the common bank
    retention_days: int = 365


class Stored(BaseModel):
    candidate_id: UUID
    connector_key: str
    new: bool  # a profile created now (not one already in the bank)


class Forgotten(BaseModel):
    """What a permanent delete removed that callers still act on."""
    keys: list[tuple[str, bytes]]  # (kind, HMAC) for the block list
    file_ids: list[UUID]


class BankGrowth(BaseModel):
    """The workspace's Talent Bank size and freshness (PRD §11.3)."""
    total: int
    added: int  # in the range
    fresh: int  # profile refreshed in the last 180 days
