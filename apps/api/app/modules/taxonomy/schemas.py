from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class Place(BaseModel):
    id: int  # GeoNames id
    name: str
    country_code: str
    timezone: str


class Skill(BaseModel):
    id: UUID
    label: str  # the preferred English name
    kind: Literal["skill", "knowledge", "tool", "language"]
    matched: str | None = None  # the synonym that matched, when it isn't the label


class Title(BaseModel):
    id: UUID
    label: str
    matched: str | None = None


class SkillTerms(BaseModel):
    """A skill's names in every language and the skills next to it (sourcing, AI spec §7.1)."""
    labels: list[str]
    related: list[UUID]  # related or broader/narrower, either way


class Coords(BaseModel):
    lat: float
    lon: float
    country_code: str
