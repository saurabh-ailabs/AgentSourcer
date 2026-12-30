import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.deps import Current
from app.modules.notifications import service as notifications
from app.modules.notifications.schemas import DefaultsIn, Inbox, Preferences, PreferencesIn, ReadIn

router = APIRouter(tags=["notifications"])


@router.get("/notifications")
def inbox(current: Current) -> Inbox:
    return notifications.inbox(current)


@router.post("/notifications/read", status_code=204)
def mark_read(body: ReadIn, current: Current) -> None:
    notifications.mark_read(current, body)


@router.get("/notifications/events", response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {}}}})
async def events(current: Current) -> StreamingResponse:
    """Live unread count (SSE): `data: {"unread": n}` when it changes. Ends after 30 minutes;
    the browser reconnects by itself."""
    async def stream() -> AsyncIterator[str]:
        seen = None
        for tick in range(360):
            # shortcut: a count query every 5 s per open tab; push from the dispatcher (Redis
            # pub/sub) when tabs times workspaces gets into the thousands.
            now = await run_in_threadpool(notifications.unread, current)
            if now != seen:
                seen = now
                yield f"data: {json.dumps({'unread': now})}\n\n"
            elif tick % 3 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(5)
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform",
                                      "X-Accel-Buffering": "no"})


@router.get("/settings/notifications")
def preferences(current: Current) -> Preferences:
    return notifications.preferences(current)


@router.put("/settings/notifications")
def save_preferences(body: PreferencesIn, current: Current) -> Preferences:
    return notifications.save_preferences(current, body)


@router.put("/settings/notifications/defaults")
def save_defaults(body: DefaultsIn, current: Current) -> Preferences:
    return notifications.save_defaults(current, body)
