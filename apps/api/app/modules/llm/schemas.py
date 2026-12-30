"""Output schemas of LLM tasks (SOURCING_AI_SPEC §9.5) and the provider-key view."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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


class NlFilter(BaseModel):
    """`filter.nl_to_query` v1: a recruiter's sentence as talent bank filters. Labels are
    resolved to taxonomy ids by the caller; anything not filterable lands in ignored."""
    model_config = _STRICT
    keywords: str | None
    skills: list[str]
    skills_mode: Literal["all", "any"]
    locations: list[str]
    experience_min: float | None
    experience_max: float | None
    company: str | None
    ignored: list[str]



class Coverage(BaseModel):
    model_config = _STRICT
    skill: str
    status: Literal["present", "partial", "missing"]
    evidence: str | None  # copied from the candidate summary; checked by the caller


class Ranked(BaseModel):
    model_config = _STRICT
    id: str  # the short id the candidate had in the batch ("c01")
    score: int = Field(ge=0, le=100)
    coverage: list[Coverage]
    reasons: list[str] = Field(max_length=3)
    concerns: list[str] = Field(max_length=3)


class Rerank(BaseModel):
    """`match.rerank` v1 (SOURCING_AI_SPEC §7.2–7.3): one batch of candidates scored
    against the brief. Evidence is verified against the profile afterwards (§7.4)."""
    model_config = _STRICT
    results: list[Ranked]

class JdFlag(BaseModel):
    model_config = _STRICT
    text: str  # copied from the description; checked by the caller
    attribute: Literal["age", "gender", "family status", "religion", "caste", "nationality",
                       "appearance", "disability"]


class JdParse(BaseModel):
    """`jd.parse` v1 (SOURCING_AI_SPEC §3): a job description as job-form fields. Labels are
    resolved to taxonomy ids by the caller; the recruiter confirms before anything is saved.
    shortcut: no seniority, domains, companies or hard filters yet: the job has no fields
    for them; add them with those fields."""
    model_config = _STRICT
    title: str | None
    experience_min: float | None
    experience_max: float | None
    must_have: list[str]
    nice_to_have: list[str]
    locations: list[str]
    work_mode: Literal["onsite", "hybrid", "remote"] | None
    education: list[str]
    certifications: list[str]
    fairness_flags: list[JdFlag]


Provider = Literal["anthropic", "openai", "deepseek", "openai_compatible"]


class KeyStatus(BaseModel):
    """Which provider and key the workspace's AI calls use. The key itself only comes back
    from reveal. own_key is false while the platform's Anthropic key is in use."""
    own_key: bool
    provider: Provider = "anthropic"
    model: str | None = None
    base_url: str | None = None
    has_key: bool = False  # an OpenAI-compatible server may run without one
    last4: str | None
    updated_at: datetime | None
    updated_by_name: str | None = None
    platform_key: bool  # the platform fallback exists


class KeyIn(BaseModel):
    """Save a provider. api_key may be left out to keep the saved key of the same provider."""
    provider: Provider = "anthropic"
    api_key: str | None = Field(None, max_length=300, pattern=r"^\S{8,}$")
    model: str | None = Field(None, max_length=100, pattern=r"^[\w.:/@-]+$")
    base_url: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def _fits_provider(self) -> "KeyIn":
        if self.provider == "anthropic":
            if self.api_key and not self.api_key.startswith("sk-ant-"):
                raise ValueError("anthropic_key_format")
            self.model = self.base_url = None  # Anthropic models come from the task config
        elif not self.model:
            raise ValueError("model_required")
        if self.provider == "openai_compatible":
            if not self.base_url or not self.base_url.startswith(("https://", "http://")):
                raise ValueError("base_url_required")
            self.base_url = self.base_url.rstrip("/")
        else:
            self.base_url = None
        return self


class KeyOut(BaseModel):
    api_key: str
