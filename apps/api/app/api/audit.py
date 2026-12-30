from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.deps import Current
from app.modules.compliance import service as compliance
from app.modules.compliance.schemas import AuditFilter, AuditPage

router = APIRouter(tags=["audit"])


@router.get("/settings/audit")
def audit_log(f: Annotated[AuditFilter, Query()], current: Current,
              cursor: str | None = None) -> AuditPage:
    """The workspace's audit log, newest first, 50 at a time."""
    return compliance.audit_log(current, f, cursor)


@router.post("/settings/audit/export", response_class=Response,
             responses={200: {"content": {"text/csv": {}}}})
def export(body: AuditFilter, current: Current) -> Response:
    # POST: the export writes its own audit entry, so it is not a plain link.
    return Response("\ufeff" + compliance.audit_csv(current, body), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="audit-log.csv"',
                             "Cache-Control": "no-store"})
