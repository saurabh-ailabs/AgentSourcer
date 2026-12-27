from fastapi import APIRouter, HTTPException, Request, Response

from app.api.deps import (
    Current,
    clear_session_cookie,
    client_ip,
    set_csrf_cookie,
    set_session_cookie,
)
from app.modules.identity import service as identity
from app.modules.identity.schemas import (
    AcceptInvite,
    EmailOnly,
    Invite,
    InviteDetails,
    LinkEmail,
    LinkToken,
    Me,
    PasswordLogin,
    ResetPassword,
    SwitchWorkspace,
    TokenOnly,
)

router = APIRouter(tags=["auth"])

BAD_LINK = "This link is invalid, used or expired"


def _signed_in(response: Response, token: str) -> None:
    set_session_cookie(response, token)
    set_csrf_cookie(response)  # fresh CSRF token per session


@router.get("/auth/csrf", status_code=204)
def csrf(response: Response) -> None:
    set_csrf_cookie(response)


@router.post("/auth/login", status_code=204)
def login(body: PasswordLogin, request: Request, response: Response) -> None:
    try:
        token = identity.login_password(body.email, body.password, client_ip(request),
                                        request.headers.get("user-agent"))
    except identity.RateLimited:
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes.") from None
    except identity.AuthError:
        raise HTTPException(401, "Email or password is incorrect") from None
    _signed_in(response, token)


@router.post("/auth/magic-link", status_code=202)
def magic_link(body: EmailOnly) -> None:
    try:
        identity.request_magic_link(body.email)
    except identity.RateLimited:
        raise HTTPException(429, "Too many requests. Try again in 15 minutes.") from None


@router.post("/auth/magic-link/verify", status_code=204)
def magic_link_verify(body: TokenOnly, request: Request, response: Response) -> None:
    try:
        token = identity.login_magic_link(body.token, client_ip(request),
                                          request.headers.get("user-agent"))
    except identity.AuthError:
        raise HTTPException(400, BAD_LINK) from None
    _signed_in(response, token)


@router.post("/auth/password-reset", status_code=202)
def password_reset(body: EmailOnly) -> None:
    try:
        identity.request_password_reset(body.email)
    except identity.RateLimited:
        raise HTTPException(429, "Too many requests. Try again in 15 minutes.") from None


@router.post("/auth/password-reset/confirm", status_code=204)
def password_reset_confirm(body: ResetPassword, request: Request, response: Response) -> None:
    try:
        token = identity.reset_password(body.token, body.password, client_ip(request),
                                        request.headers.get("user-agent"))
    except identity.AuthError:
        raise HTTPException(400, BAD_LINK) from None
    _signed_in(response, token)


# POST, not GET, so tokens never land in access logs.
@router.post("/auth/link/email")
def link_email(body: LinkToken) -> LinkEmail:
    try:
        return identity.link_email(body.token, body.purpose)
    except identity.AuthError:
        raise HTTPException(400, BAD_LINK) from None


@router.post("/auth/invite/details")
def invite_details(body: TokenOnly) -> InviteDetails:
    try:
        return identity.invite_details(body.token)
    except identity.AuthError:
        raise HTTPException(400, BAD_LINK) from None


@router.post("/auth/invite/accept", status_code=204)
def invite_accept(body: AcceptInvite, request: Request, response: Response) -> None:
    try:
        token = identity.accept_invite(body.token, body.full_name, body.password,
                                       client_ip(request), request.headers.get("user-agent"))
    except identity.ProfileRequired:
        raise HTTPException(422, "Name and password are required for a new account") from None
    except identity.AuthError:
        raise HTTPException(400, BAD_LINK) from None
    _signed_in(response, token)


@router.post("/auth/logout", status_code=204)
def logout(current: Current, response: Response) -> None:
    identity.logout(current)
    clear_session_cookie(response)


@router.get("/me")
def me(current: Current) -> Me:
    return identity.get_me(current)


@router.post("/me/workspace", status_code=204)
def switch_workspace(body: SwitchWorkspace, current: Current, request: Request,
                     response: Response) -> None:
    try:
        token = identity.switch_workspace(current, body.tenant_id, client_ip(request),
                                          request.headers.get("user-agent"))
    except identity.Forbidden:
        raise HTTPException(404, "Workspace not found") from None
    _signed_in(response, token)


@router.post("/invites", status_code=202)
def invite(body: Invite, current: Current) -> None:
    try:
        identity.invite_user(current, body.email, body.role_id)
    except identity.Forbidden:
        raise HTTPException(404, "Not found") from None
