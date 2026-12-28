from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Current
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import HistoryEntry, Process, ProcessIn, Template

# Forbidden → 403, NotFound → 404, Conflict → 409: mapped once in main.py.
router = APIRouter(tags=["processes"])


@router.get("/process-templates")
def templates(current: Current) -> list[Template]:
    return workspace.list_templates()


@router.get("/processes")
def processes(current: Current) -> list[Process]:
    return workspace.list_processes(current)


@router.post("/processes", status_code=201)
def create_process(body: ProcessIn, current: Current) -> Process:
    return workspace.create_process(current, body)


@router.get("/processes/{process_id}")
def process(process_id: UUID, current: Current) -> Process:
    return workspace.get_process(current, process_id)


@router.get("/processes/{process_id}/history")
def process_history(process_id: UUID, current: Current) -> list[HistoryEntry]:
    return workspace.history(current, process_id)


@router.put("/processes/{process_id}")
def save_process(process_id: UUID, body: ProcessIn, current: Current) -> Process:
    return workspace.save_process(current, process_id, body)


@router.delete("/processes/{process_id}", status_code=204)
def archive_process(process_id: UUID, current: Current) -> None:
    workspace.set_archived(current, process_id, True)


@router.post("/processes/{process_id}/restore", status_code=204)
def restore_process(process_id: UUID, current: Current) -> None:
    workspace.set_archived(current, process_id, False)
