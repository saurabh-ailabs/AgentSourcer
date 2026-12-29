from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Current
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import Job, JobHistoryEntry, JobIn

# Forbidden → 403, NotFound → 404, Conflict → 409: mapped once in main.py.
router = APIRouter(tags=["jobs"])


@router.get("/jobs")
def jobs(current: Current, process_id: UUID | None = None,
         event_id: UUID | None = None) -> list[Job]:
    return workspace.list_jobs(current, process_id, event_id)


@router.post("/jobs", status_code=201)
def create_job(body: JobIn, current: Current) -> Job:
    return workspace.create_job(current, body)


@router.get("/jobs/{job_id}")
def job(job_id: UUID, current: Current) -> Job:
    return workspace.get_job(current, job_id)


@router.put("/jobs/{job_id}")
def save_job(job_id: UUID, body: JobIn, current: Current) -> Job:
    return workspace.save_job(current, job_id, body)


@router.get("/jobs/{job_id}/history")
def job_history(job_id: UUID, current: Current) -> list[JobHistoryEntry]:
    return workspace.job_history(current, job_id)
