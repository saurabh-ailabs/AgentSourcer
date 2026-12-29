from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.api.deps import Current, client_ip, set_csrf_cookie, set_session_cookie
from app.modules.identity import service as identity
from app.modules.identity.schemas import PlatformTenant, SharedBankAccess

router = APIRouter(tags=["platform"])


@router.get("/platform/tenants")
def tenants(current: Current) -> list[PlatformTenant]:
    return identity.platform_tenants(current)


@router.put("/platform/tenants/{tenant_id}/shared-bank", status_code=204)
def shared_bank(tenant_id: UUID, body: SharedBankAccess, current: Current) -> None:
    identity.set_shared_bank(current, tenant_id, body.shared_bank_access)


@router.post("/platform/tenants/{tenant_id}/open", status_code=204)
def open_tenant(tenant_id: UUID, current: Current, request: Request, response: Response) -> None:
    token = identity.open_tenant(current, tenant_id, client_ip(request),
                                 request.headers.get("user-agent"))
    set_session_cookie(response, token)
    set_csrf_cookie(response)  # fresh CSRF token per session
