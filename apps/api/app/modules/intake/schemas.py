from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.modules.bank.schemas import (
    Candidate,
    CandidateCard,
    CandidateIn,
    Duplicate,
    History,
)
from app.modules.taxonomy.schemas import Place
from app.modules.workspace.schemas import CandidateEntry, Note, PipelineEntry


class AddCandidate(BaseModel):
    """Add a new person (candidate) or one already in the bank (existing_id) to a job.

    A new person who may already be in the bank is refused with 409 "duplicate" unless
    keep_separate says the recruiter checked and they are someone else (PRD §6.4).
    """

    candidate: CandidateIn | None = None
    existing_id: UUID | None = None
    keep_separate: bool = False
    note: str | None = None

    @model_validator(mode="after")
    def _one(self) -> "AddCandidate":
        if (self.candidate is None) == (self.existing_id is None):
            raise ValueError("send candidate or existing_id")
        if self.note is not None:
            self.note = self.note.strip()[:5000] or None
        return self


class JobCandidate(PipelineEntry):
    candidate: CandidateCard


class CandidateDetail(Candidate):
    entries: list[CandidateEntry]
    notes: list[Note]


# --- Resume upload (PRD §6.4, §8.4) ---------------------------------------------------------


class UploadIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    mime_type: str = Field(max_length=100)
    size_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # computed by the browser, checked later


class UploadsIn(BaseModel):
    files: list[UploadIn] = Field(min_length=1, max_length=50)


class Upload(BaseModel):
    parse_id: UUID
    upload_url: str  # signed PUT, valid 15 minutes


ParseStatus = Literal["uploading", "queued", "parsed", "needs_review", "failed"]
# Field keys the review screen highlights; "ai" means the LLM step didn't run.
LowField = Literal["full_name", "contact", "current_title", "current_company", "location",
                   "history", "ai"]


class ResumeParse(BaseModel):
    id: UUID
    filename: str
    status: ParseStatus
    error: str | None  # unsupported_type, no_text, ocr_unavailable, too_large, ... or the
    #                    reason the LLM didn't run (no_key, budget, provider, invalid)
    candidate_id: UUID | None
    candidate_name: str | None
    created_at: datetime


class Draft(BaseModel):
    """What parsing found, for the review form. Contacts only for a role with contacts.view."""
    full_name: str | None
    email: str | None
    phone: str | None
    current_title: str | None
    current_company: str | None
    location: Place | None
    experience_years: float | None
    links: list[str]


class ParseReview(ResumeParse):
    draft: Draft
    low: list[LowField]
    duplicates: list[Duplicate]
    history: History
