import asyncio
import csv
import io
import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.deps import Current
from app.modules.bank.schemas import DuplicateRules
from app.modules.intake import service as intake
from app.modules.intake.schemas import (
    DecisionIn,
    ImportDuplicate,
    ImportIn,
    ImportJob,
    ImportStarted,
    MappingIn,
)
from app.workers import import_rows, read_import, validate_import

router = APIRouter(tags=["imports"])
_RESTING = {"mapping", "ready", "done", "failed"}  # waiting on a person, or finished


@router.get("/imports/template", response_class=Response,
            responses={200: {"content": {"text/csv": {}}}})
def template() -> Response:
    """An empty sheet with the columns the import knows (CSV)."""
    out = io.StringIO()
    csv.writer(out).writerow(intake.IMPORT_TEMPLATE)
    return Response("\ufeff" + out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="candidates.csv"'})


@router.post("/imports", status_code=201)
def start(body: ImportIn, current: Current) -> ImportStarted:
    return intake.start_import(current, body)


@router.post("/imports/{import_id}/uploaded")
def uploaded(import_id: UUID, current: Current) -> ImportJob:
    """Call after the browser's PUT; safe to call again (it re-queues a waiting read)."""
    job = intake.import_uploaded(current, import_id)
    if job.status == "reading" and current.tenant_id:
        read_import.delay(str(current.tenant_id), str(import_id))
    return job


@router.get("/imports")
def recent(current: Current, job_id: UUID | None = None,
           event_id: UUID | None = None) -> list[ImportJob]:
    """Imports of the last 30 days into a job, an event, or (neither given) the bank."""
    return intake.recent_imports(current, job_id, event_id)


@router.get("/imports/{import_id}")
def get(import_id: UUID, current: Current) -> ImportJob:
    return intake.get_import(current, import_id)


@router.get("/imports/{import_id}/events", response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {}}}})
async def events(import_id: UUID, current: Current) -> StreamingResponse:
    """Live progress (SSE): `data: {"status": ..., "processed": n}` on each change. Ends when
    the import waits on a person or is finished, or after 30 minutes."""
    async def stream() -> AsyncIterator[str]:
        seen = None
        for tick in range(1800):
            now = await run_in_threadpool(intake.import_status, current, import_id)
            if now != seen:
                seen = now
                yield f"data: {json.dumps({'status': now[0], 'processed': now[1]})}\n\n"
            if now[0] in _RESTING:
                return
            if tick % 15 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform",
                                      "X-Accel-Buffering": "no"})


@router.put("/imports/{import_id}/mapping")
def set_mapping(import_id: UUID, body: MappingIn, current: Current) -> ImportJob:
    """Save the mapping and check every row (the preview)."""
    job = intake.set_import_mapping(current, import_id, body)
    if current.tenant_id:
        validate_import.delay(str(current.tenant_id), str(import_id))
    return job


@router.post("/imports/{import_id}/run")
def run(import_id: UUID, current: Current) -> ImportJob:
    """Import the valid rows."""
    job = intake.run_import(current, import_id)
    if current.tenant_id:
        import_rows.delay(str(current.tenant_id), str(import_id))
    return job


@router.get("/imports/{import_id}/failed-rows")
def failed_rows(import_id: UUID, current: Current) -> dict[str, str]:
    """A signed download link for the failed rows (xlsx), valid 15 minutes."""
    return {"url": intake.import_error_file(current, import_id)}


@router.get("/imports/{import_id}/duplicates")
def duplicates(import_id: UUID, current: Current) -> list[ImportDuplicate]:
    return intake.import_duplicates(current, import_id)


@router.post("/imports/{import_id}/duplicates/approve")
def approve(import_id: UUID, body: DecisionIn, current: Current) -> dict[str, int]:
    """Update each matched candidate from the sheet and add them to the row's job."""
    return {"count": intake.approve_duplicates(current, import_id, body)}


@router.post("/imports/{import_id}/duplicates/skip")
def skip(import_id: UUID, body: DecisionIn, current: Current) -> dict[str, int]:
    return {"count": intake.skip_duplicates(current, import_id, body)}


@router.post("/imports/{import_id}/duplicates/undo")
def undo(import_id: UUID, body: DecisionIn, current: Current) -> dict[str, int]:
    """Put approved or skipped rows back to waiting (an approval's changes are taken back)."""
    return {"count": intake.undo_duplicates(current, import_id, body)}


@router.get("/settings/duplicates")
def duplicate_rules(current: Current) -> DuplicateRules:
    return intake.duplicate_rules(current)


@router.put("/settings/duplicates")
def set_duplicate_rules(body: DuplicateRules, current: Current) -> DuplicateRules:
    return intake.set_duplicate_rules(current, body)
