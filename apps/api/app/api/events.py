from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Current
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import Event, EventHistoryEntry, EventIn, EventJobIn

# Forbidden → 403, NotFound → 404, Conflict → 409: mapped once in main.py.
router = APIRouter(tags=["events"])


@router.get("/events")
def events(current: Current) -> list[Event]:
    return workspace.list_events(current)


@router.post("/events", status_code=201)
def create_event(body: EventIn, current: Current) -> Event:
    return workspace.create_event(current, body)


@router.get("/events/{event_id}")
def event(event_id: UUID, current: Current) -> Event:
    return workspace.get_event(current, event_id)


@router.put("/events/{event_id}")
def save_event(event_id: UUID, body: EventIn, current: Current) -> Event:
    return workspace.save_event(current, event_id, body)


@router.get("/events/{event_id}/history")
def event_history(event_id: UUID, current: Current) -> list[EventHistoryEntry]:
    return workspace.event_history(current, event_id)


@router.post("/events/{event_id}/jobs", status_code=204)
def add_job(event_id: UUID, body: EventJobIn, current: Current) -> None:
    workspace.set_event_job(current, event_id, body.job_id, True)


@router.delete("/events/{event_id}/jobs/{job_id}", status_code=204)
def remove_job(event_id: UUID, job_id: UUID, current: Current) -> None:
    workspace.set_event_job(current, event_id, job_id, False)
