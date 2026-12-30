import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.deps import Current
from app.modules.intake import service as intake
from app.modules.intake.schemas import (
    AddCandidate,
    JobCandidate,
    ParseReview,
    ResumeParse,
    Upload,
    UploadsIn,
)
from app.workers import parse_resume

router = APIRouter(tags=["resumes"])
_DONE = {"parsed", "needs_review", "failed"}


@router.post("/jobs/{job_id}/resume-uploads", status_code=201)
def start_uploads(job_id: UUID, body: UploadsIn, current: Current) -> list[Upload]:
    return intake.start_uploads(current, job_id, body)


@router.post("/resume-parses/{parse_id}/uploaded")
def uploaded(parse_id: UUID, current: Current) -> ResumeParse:
    """Call after the browser's PUT; safe to call again (it re-queues a waiting parse)."""
    p = intake.uploaded(current, parse_id)
    if p.status == "queued" and current.tenant_id:
        parse_resume.delay(str(current.tenant_id), str(parse_id))
    return p


@router.get("/jobs/{job_id}/resume-parses")
def job_parses(job_id: UUID, current: Current) -> list[ResumeParse]:
    return intake.job_parses(current, job_id)


@router.get("/resume-parses/events", response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {}}}})
async def events(current: Current,
                 ids: Annotated[list[UUID], Query(max_length=50)]) -> StreamingResponse:
    """Live progress (SSE): one `data:` line per change, each a ResumeParse as JSON. Ends when
    every upload is done, or after 10 minutes."""
    async def stream() -> AsyncIterator[str]:
        seen: dict[UUID, str] = {}
        for tick in range(600):
            rows = await run_in_threadpool(intake.statuses, current, ids)
            for p in rows:
                if seen.get(p.id) != p.status:
                    seen[p.id] = p.status
                    yield f"data: {json.dumps(p.model_dump(mode='json'))}\n\n"
            if rows and all(p.status in _DONE for p in rows):
                return
            if tick % 15 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform",
                                      "X-Accel-Buffering": "no"})


@router.get("/resume-parses/{parse_id}")
def review(parse_id: UUID, current: Current) -> ParseReview:
    return intake.review_resume(current, parse_id)


@router.post("/resume-parses/{parse_id}/confirm", status_code=201)
def confirm(parse_id: UUID, body: AddCandidate, current: Current) -> JobCandidate:
    return intake.confirm_resume(current, parse_id, body)


@router.delete("/resume-parses/{parse_id}", status_code=204)
def dismiss(parse_id: UUID, current: Current) -> Response:
    intake.dismiss_resume(current, parse_id, True)
    return Response(status_code=204)


@router.post("/resume-parses/{parse_id}/restore", status_code=204)
def restore(parse_id: UUID, current: Current) -> Response:
    intake.dismiss_resume(current, parse_id, False)
    return Response(status_code=204)


@router.get("/candidates/{candidate_id}/resumes/{file_id}")
def resume_link(candidate_id: UUID, file_id: UUID, current: Current) -> dict[str, str]:
    """A signed download link, valid 15 minutes."""
    return {"url": intake.resume_url(current, candidate_id, file_id)}
