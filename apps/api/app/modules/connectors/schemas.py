"""Connector schemas (PRD §9.2, SOURCING_AI_SPEC §4)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class QuerySkill(BaseModel):
    skill_id: UUID
    label: str
    must: bool


class SearchQuery(BaseModel):
    """What a run asks the sources for, built from the brief (deterministic, §4.1)."""
    title: str
    skills: list[QuerySkill]
    cities: list[tuple[int, str]]  # (place id, city name); empty = anywhere
    country_code: str | None = None


# Sources a run can use now (sources.SOURCES), and job boards that need the workspace's own
# account (PRD §9.1; none is connected yet).
SourceKey = Literal["github", "stackexchange", "orcid", "xray"]
BoardKey = Literal["naukri", "indeed", "dice"]


class SourceChoice(BaseModel):
    """A source for a job's run: suggested from its countries and role (PRD §9.3)."""
    key: SourceKey | BoardKey
    recommended: bool
    needs: Literal["key", "account"] | None  # None: it can run now


# Sources a workspace can give a key: GitHub (optional, higher limits) and X-ray (a Brave
# Search API key; without one X-ray doesn't run).
KeyedSource = Literal["github", "xray"]


class TokenStatus(BaseModel):
    has_token: bool
    last4: str | None
    updated_by_name: str | None
    updated_at: datetime | None


class SourcesStatus(BaseModel):
    github: TokenStatus
    xray: TokenStatus


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=255)
