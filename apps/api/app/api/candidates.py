from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Current
from app.modules.bank.schemas import CandidateIn, Duplicate
from app.modules.intake import service as intake
from app.modules.intake.schemas import AddCandidate, CandidateDetail, JobCandidate
from app.modules.workspace.schemas import MoveIn, Note, NoteIn

# Forbidden → 403, NotFound → 404, Conflict → 409: mapped once in main.py.
router = APIRouter(tags=["candidates"])


@router.post("/candidates/duplicates")
def duplicates(body: CandidateIn, current: Current) -> list[Duplicate]:
    return intake.duplicates(current, body)


@router.get("/jobs/{job_id}/candidates")
def job_candidates(job_id: UUID, current: Current) -> list[JobCandidate]:
    return intake.job_candidates(current, job_id)


@router.post("/jobs/{job_id}/candidates", status_code=201)
def add_candidate(job_id: UUID, body: AddCandidate, current: Current) -> JobCandidate:
    return intake.add_to_job(current, job_id, body)


@router.patch("/pipeline-entries/{entry_id}")
def move(entry_id: UUID, body: MoveIn, current: Current) -> JobCandidate:
    return intake.move(current, entry_id, body)


@router.get("/candidates/{candidate_id}")
def candidate(candidate_id: UUID, current: Current) -> CandidateDetail:
    return intake.get_candidate(current, candidate_id)


@router.post("/candidates/{candidate_id}/notes", status_code=201)
def add_note(candidate_id: UUID, body: NoteIn, current: Current) -> Note:
    return intake.add_note(current, candidate_id, body.body)
