from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import (
    ai,
    analytics,
    audit,
    auth,
    bank,
    candidates,
    careers,
    comms,
    connectors,
    events,
    imports,
    jobs,
    notifications,
    org,
    platform,
    privacy,
    processes,
    resumes,
    sourcing,
    taxonomy,
)
from app.api.deps import check_csrf
from app.core.db import engine
from app.modules.identity import service as identity

app = FastAPI(title="API", version="0.1.0")
app.include_router(auth.router, dependencies=[Depends(check_csrf)])
app.include_router(org.router, dependencies=[Depends(check_csrf)])
app.include_router(processes.router, dependencies=[Depends(check_csrf)])
app.include_router(jobs.router, dependencies=[Depends(check_csrf)])
app.include_router(events.router, dependencies=[Depends(check_csrf)])
app.include_router(taxonomy.router, dependencies=[Depends(check_csrf)])
app.include_router(candidates.router, dependencies=[Depends(check_csrf)])
app.include_router(resumes.router, dependencies=[Depends(check_csrf)])
app.include_router(imports.router, dependencies=[Depends(check_csrf)])
app.include_router(ai.router, dependencies=[Depends(check_csrf)])
app.include_router(bank.router, dependencies=[Depends(check_csrf)])
app.include_router(platform.router, dependencies=[Depends(check_csrf)])
app.include_router(sourcing.router, dependencies=[Depends(check_csrf)])
app.include_router(connectors.router, dependencies=[Depends(check_csrf)])
app.include_router(privacy.router, dependencies=[Depends(check_csrf)])
app.include_router(audit.router, dependencies=[Depends(check_csrf)])
app.include_router(analytics.router, dependencies=[Depends(check_csrf)])
app.include_router(careers.router, dependencies=[Depends(check_csrf)])
app.include_router(careers.public)
app.include_router(notifications.router, dependencies=[Depends(check_csrf)])
app.include_router(comms.router, dependencies=[Depends(check_csrf)])
app.include_router(comms.public)

# Service errors → HTTP, in one place. Other tenants' rows are invisible (RLS), so they are 404.
_STATUS = {identity.Forbidden: (403, "You don't have permission to do this"),
           identity.NotFound: (404, "Not found")}


@app.exception_handler(identity.Forbidden)
@app.exception_handler(identity.NotFound)
def _service_error(_: Request, exc: Exception) -> JSONResponse:
    status, detail = _STATUS[type(exc)]
    return JSONResponse({"detail": detail}, status_code=status)


@app.exception_handler(identity.Conflict)
def _conflict(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.get("/health")
def health() -> dict[str, str]:
    with engine.connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok", "database": "ok"}
