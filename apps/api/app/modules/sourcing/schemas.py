"""Sourcing schemas (PRD §7, SOURCING_AI_SPEC §3.3, §7.3)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.modules.connectors.schemas import SourceChoice, SourceKey
from app.modules.taxonomy.schemas import Place, Skill
from app.modules.workspace.schemas import Clash

Status = Literal["queued", "running", "paused", "completed", "cancelled", "failed"]
Decision = Literal["pending", "accepted", "rejected", "saved"]
RejectReason = Literal["too_junior", "too_senior", "missing_skill", "wrong_location",
                       "wrong_background", "other"]
CoverageStatus = Literal["present", "partial", "missing", "unverified"]
Depth = Literal["bank", "standard"]


class BriefSkill(BaseModel):
    skill_id: UUID | None
    label: str
    synonyms: list[str]  # other names (taxonomy labels); a match counts as the skill
    related: list[UUID]  # nearby skills: a match counts 0.6


class BriefLocation(BaseModel):
    place_id: int
    label: str
    radius_km: int = 50


class FairnessFlag(BaseModel):
    """Words in the job asking for a protected attribute: shown, never a filter (§7.8)."""
    text: str
    attribute: str



class JdIn(BaseModel):
    title: str = Field(default="", max_length=200)
    description: str = Field(min_length=1, max_length=50_000)


class JdSuggestions(BaseModel):
    """What a job description says, for the recruiter to pick into the job form (§3).
    Nothing is saved. Without AI only skills and years come back (word match)."""
    ai_used: bool
    title: str | None
    experience_min: float | None
    experience_max: float | None
    work_mode: Literal["onsite", "hybrid", "remote"] | None
    must_have: list[Skill]
    nice_to_have: list[Skill]
    locations: list[Place]
    education: list[str]
    certifications: list[str]
    fairness_flags: list[FairnessFlag]
    unmatched: list[str]  # names the AI gave that aren't in the skill or city lists

class Brief(BaseModel):
    """What a run searches for (§3.3), built from the job's own fields. jd.parse only suggests
    values for those fields (JdSuggestions); the job form is the editor."""
    title: str
    title_id: UUID | None
    alternatives: list[str]
    experience_min: float | None
    experience_max: float | None
    must_have: list[BriefSkill]
    nice_to_have: list[BriefSkill]
    locations: list[BriefLocation]
    work_mode: Literal["onsite", "hybrid", "remote"] | None
    education: list[str]
    certifications: list[str]
    excluded_companies: list[str] = []
    fairness_flags: list[FairnessFlag]


class Features(BaseModel):
    """Pre-score feature values 0–1 (§7.1.2); None means not enough data (counted as 0.5)."""
    must_have: float | None
    title: float | None
    experience: float | None
    semantic: float | None
    nice_to_have: float | None
    location: float | None
    recency: float | None


class CoverageItem(BaseModel):
    skill: str
    status: CoverageStatus
    evidence: str | None


class JobScore(BaseModel):
    """How well someone in a job's pipeline fits it (PRD §6.5 Match insight). The rules score
    (free, always current), or the sourcing run's score for someone accepted from one."""
    score: int  # 0–100
    coverage: list[CoverageItem]
    features: Features
    from_sourcing: bool  # the score of the run they were accepted from (may include AI)
    ai: bool = False  # the AI ranked and explained it (evidence checked, §7.4)
    reasons: list[str] = []
    concerns: list[str] = []
    explaining: bool = False  # an AI explanation was asked for and isn't back yet


class ExplainIn(BaseModel):
    """Who to explain; None = everyone in the job."""
    candidate_ids: list[UUID] | None = Field(None, max_length=200)


class ExplainOut(BaseModel):
    queued: int


class RunIn(BaseModel):
    requested_count: int = Field(50, ge=10, le=100)
    # bank: the talent bank only. standard: also the free public sources when the bank has
    # too few strong matches. deep comes with the deep review.
    depth: Depth = "bank"
    # The public sources to use (standard depth); None = the ones suggested for the job.
    sources: list[SourceKey] | None = None


class Run(BaseModel):
    id: UUID
    job_id: UUID
    status: Status
    current_step: str | None
    stage_counts: dict[str, int]
    requested_count: int
    depth: Depth
    sources: list[str]  # the public sources it may use (empty for a bank-only run)
    ai_used: bool
    parent_run_id: UUID | None  # set on a "Find more" run: it continues that run
    started_by_name: str
    created_at: datetime
    finished_at: datetime | None


class Estimate(BaseModel):
    requested_count: int
    ai: bool  # an AI provider is set: results get scores and reasons from it
    # Only the platform admin sees these (None for everyone else); 0 without AI.
    cost_usd: float | None
    tokens: int | None


class SourcingView(BaseModel):
    """The Sourcing tab: what a run would search for, what it costs, and recent runs."""
    brief: Brief
    estimate: Estimate
    can_run: bool
    runs: list[Run]
    sources: list[SourceChoice]  # for the job's countries and role (PRD §9.3)


class Match(BaseModel):
    id: UUID
    candidate_id: UUID
    full_name: str
    current_title: str | None
    current_company: str | None
    location: Place | None
    rank: int
    final_score: int
    feature_score: int
    llm_score: int | None  # None: ranked by rules only ("AI explanation unavailable")
    features: Features
    coverage: list[CoverageItem]
    reasons: list[str]
    concerns: list[str]
    decision: Decision
    decision_reason: RejectReason | None
    in_pipeline: bool
    clashes: list[Clash]  # other people's open jobs they're active in (PRD §6.8)
    sources: list[str]  # where the person was found: bank, github, stackexchange, orcid


class RunResults(BaseModel):
    run: Run
    matches: list[Match]  # this run's and the runs it continues, best first
    learned: bool  # the ranking already follows this job's accept/reject decisions (§7.6)


class DecisionIn(BaseModel):
    decision: Decision
    reason: RejectReason | None = None


class Progress(BaseModel):
    status: Status
    current_step: str | None
    stage_counts: dict[str, int]


class BulkAcceptIn(BaseModel):
    """Accept top N, or all above a score, or both (the top N of those above it)."""
    top: int | None = Field(None, ge=1, le=200)
    min_score: int | None = Field(None, ge=0, le=100)

    @model_validator(mode="after")
    def _one(self) -> "BulkAcceptIn":
        if self.top is None and self.min_score is None:
            raise ValueError("top or min_score")
        return self


class MatchIds(BaseModel):
    match_ids: list[UUID] = Field(max_length=200)


class RunStats(BaseModel):
    """A job's sourcing runs in a date range, for its dashboard (PRD §11.1). No cost: the
    platform owner's business only."""
    runs: int
    found: int
    accepted: int
