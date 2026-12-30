import ipaddress
import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response

from app.core.config import settings
from app.modules.identity import service as identity

SESSION_COOKIE = "session"
CSRF_COOKIE = "csrf"
CSRF_HEADER = "x-csrf-token"


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, max_age=int(identity.SESSION_TTL.total_seconds()),
        httponly=True, secure=bool(settings.cookie_secure), samesite="lax",
        domain=settings.cookie_domain, path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, domain=settings.cookie_domain, path="/")


def set_csrf_cookie(response: Response) -> str:
    # Double-submit: readable by the web app, which echoes it in the header.
    token = secrets.token_urlsafe(24)
    response.set_cookie(CSRF_COOKIE, token, httponly=False, secure=bool(settings.cookie_secure),
                        samesite="lax", domain=settings.cookie_domain, path="/")
    return token


def check_csrf(request: Request) -> None:
    """Every request that changes data must echo the csrf cookie in a header."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise HTTPException(403, "Missing or invalid CSRF token")


def client_ip(request: Request) -> str | None:
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:  # not an IP (test client, unix socket)
        return None


def current_session(request: Request) -> identity.CurrentSession:
    token = request.cookies.get(SESSION_COOKIE)
    current = identity.resolve_session(token) if token else None
    if current is None:
        raise HTTPException(401, "Not signed in")
    identity.audit_platform_request(current, request.method, request.url.path)
    return current


Current = Annotated[identity.CurrentSession, Depends(current_session)]
