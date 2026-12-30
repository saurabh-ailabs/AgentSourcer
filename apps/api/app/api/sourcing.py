import asyncio
import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.deps import Current
from app.modules.sourcing import service as sourcing
from app.modules.sourcing.schemas import (
    BulkAcceptIn,
    DecisionIn,
    Estimate,
    ExplainIn,
    ExplainOut,
    JdIn,
    JdSuggestions,
    Match,
    MatchIds,
    Run,
    RunIn,
    RunResults,
    SourcingView,
)
from app.workers import explain_candidates, sourcing_run

router = APIRouter(tags=["sourcing"])
_DONE = {"completed", "cancelled", "failed"}


@router.post("/jobs/parse-description")
def parse_description(body: JdIn, current: Current) -> JdSuggestions:
    """Suggestions for the job form from its description; nothing is saved."""
    return sourcing.parse_description(current, body)


@router.get("/jobs/{job_id}/sourcing")
def overview(job_id: UUID, current: Current) -> SourcingView:
    """The job's Sourcing tab: brief, cost preview and recent runs."""
    return sourcing.overview(current, job_id)


@router.get("/jobs/{job_id}/explain")
def explain_estimate(job_id: UUID, current: Current) -> Estimate:
    """Before "Explain with AI": whether AI is set up and how many people it would read
    (the cost only for the platform admin)."""
    return sourcing.explain_estimate(current, job_id)


@router.post("/jobs/{job_id}/explain", status_code=202)
def explain(job_id: UUID, body: ExplainIn, current: Current) -> ExplainOut:
    """AI ranks and explains people already in the job, in the background. 409 no_ai."""
    out = sourcing.explain(current, job_id, body)
    if out.queued and current.tenant_id:
        explain_candidates.delay(str(current.tenant_id), str(job_id))
    return out


@router.post("/jobs/{job_id}/sourcing/runs", status_code=201)
def start(job_id: UUID, body: RunIn, current: Current) -> Run:
    run = sourcing.start_run(current, job_id, body)
    if current.tenant_id:
        sourcing_run.delay(str(current.tenant_id), str(run.id))
    return run


@router.get("/sourcing/runs/{run_id}")
def results(run_id: UUID, current: Current) -> RunResults:
    return sourcing.results(current, run_id)


@router.get("/sourcing/runs/{run_id}/events", response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {}}}})
async def events(run_id: UUID, current: Current) -> StreamingResponse:
    """Live progress (SSE): `data: {"status", "current_step", "stage_counts"}` on each change.
    Ends when the run is finished, or after 10 minutes."""
    await run_in_threadpool(sourcing.progress, current, run_id)  # 404 before the stream starts

    async def stream() -> AsyncIterator[str]:
        seen = None
        for tick in range(600):
            now = (await run_in_threadpool(sourcing.progress, current, run_id)).model_dump()
            if now != seen:
                seen = now
                yield f"data: {json.dumps(now)}\n\n"
            if now["status"] in _DONE:
                return
            if tick % 15 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform",
                                      "X-Accel-Buffering": "no"})


@router.post("/sourcing/matches/{match_id}/decision")
def decide(match_id: UUID, body: DecisionIn, current: Current) -> Match:
    return sourcing.decide(current, match_id, body)


@router.post("/sourcing/runs/{run_id}/more", status_code=201)
def find_more(run_id: UUID, current: Current) -> Run:
    """Find more: a new run continuing this one, without anyone it already showed."""
    run = sourcing.find_more(current, run_id)
    if current.tenant_id:
        sourcing_run.delay(str(current.tenant_id), str(run.id))
    return run


@router.post("/sourcing/runs/{run_id}/accept")
def accept_many(run_id: UUID, body: BulkAcceptIn, current: Current) -> MatchIds:
    """Accept top N / all above a score, in one go. Returns the matches accepted."""
    return sourcing.accept_many(current, run_id, body)


@router.post("/sourcing/runs/{run_id}/accept/undo")
def undo_accept(run_id: UUID, body: MatchIds, current: Current) -> MatchIds:
    return sourcing.undo_accept(current, run_id, body)
