"""Output schemas of LLM tasks (SOURCING_AI_SPEC §9.5) and the provider-key view."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

_STRICT = ConfigDict(extra="forbid")
Month = str  # "YYYY-MM"


class Experience(BaseModel):
    model_config = _STRICT
    company: str
    title: str
    start: Month | None
    end: Month | None
    is_current: bool


class Education(BaseModel):
    model_config = _STRICT
    institution: str
    degree: str | None
    field: str | None
    start_year: int | None
    end_year: int | None


class Skill(BaseModel):
    model_config = _STRICT
    label: str
    evidence: str | None


class ResumeStructure(BaseModel):
    """`resume.structure` v1. Every field is required (nullable), as structured outputs want."""
    model_config = _STRICT
    headline: str | None
    current_title: str | None
    current_company: str | None
    location: str | None
    experiences: list[Experience]  # intake keeps the first 30, educations 10, skills 30
    educations: list[Education]
    skills: list[Skill]


class KeyStatus(BaseModel):
    """Which key the workspace's AI calls use. The key itself only comes back from reveal."""
    own_key: bool
    last4: str | None
    updated_at: datetime | None
    updated_by_name: str | None = None
    platform_key: bool  # the platform fallback exists


class KeyIn(BaseModel):
    api_key: str = Field(min_length=20, max_length=300, pattern=r"^sk-ant-[A-Za-z0-9_\-]+$")


class KeyOut(BaseModel):
    api_key: str
