from uuid import UUID

from pydantic import BaseModel, model_validator

from app.modules.bank.schemas import Candidate, CandidateCard, CandidateIn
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
