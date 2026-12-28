"""Sign-in flows end to end through the API. Synthetic data only."""

import re
from collections.abc import Iterator
from uuid import UUID

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from httpx2 import Request
from sqlalchemy import text
from uuid_utils.compat import uuid7

from app.core.tenant import tenant_session
from app.main import app
from app.modules.identity import service

PASSWORD = "correct-horse-battery"
_hash = PasswordHasher().hash(PASSWORD)


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(service, "send_email", lambda to, subject, body: sent.append((to, body)))
    return sent


def browser() -> TestClient:
    """Acts like the web app: echoes the current csrf cookie on every request."""
    c = TestClient(app)

    def add_csrf(request: Request) -> None:
        request.headers["x-csrf-token"] = c.cookies.get("csrf") or ""

    c.event_hooks["request"] = [add_csrf]
    c.get("/auth/csrf")
    return c


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def token_from(body: str) -> str:
    match = re.search(r"token=([\w-]+)", body)
    assert match
    return match.group(1)


def make_workspace(email: str | None = None, permissions: tuple[str, ...] = ()) -> dict[str, UUID]:
    """A tenant with a role and an active user (new, or `email` if given)."""
    t, r = uuid7(), uuid7()
    with tenant_session(t) as s:
        s.execute(text("INSERT INTO identity.tenants (id, name, slug, region, default_timezone,"
                       " default_currency) VALUES (:t, :n, :slug, 'in', 'Asia/Kolkata', 'INR')"),
                  {"t": t, "n": f"ws-{t}", "slug": f"ws-{t}"})
        s.execute(text("INSERT INTO identity.roles (id, tenant_id, name, permissions, scope)"
                       " VALUES (:r, :t, 'Admin', :p, 'tenant')"),
                  {"r": r, "t": t, "p": list(permissions)})
        user = s.execute(text("SELECT id FROM identity.users WHERE email = :e"),
                         {"e": email}).scalar() if email else None
        if user is None:
            user = uuid7()
            s.execute(text("INSERT INTO identity.users (id, email, full_name, password_hash,"
                           " status) VALUES (:u, :e, 'Test User', :h, 'active')"),
                      {"u": user, "e": email or f"{user}@example.com", "h": _hash})
        s.execute(text("INSERT INTO identity.memberships (id, tenant_id, user_id, role_id,"
                       " status, number) VALUES (:id, :t, :u, :r, 'active', 1)"),
                  {"id": uuid7(), "t": t, "u": user, "r": r})
    return {"tenant": t, "role": r, "user": user}


def email_of(user: UUID) -> str:
    return f"{user}@example.com"


def test_password_login_and_me(client: TestClient) -> None:
    ws = make_workspace()
    r = client.post("/auth/login", json={"email": email_of(ws["user"]), "password": PASSWORD})
    assert r.status_code == 204
    me = client.get("/me").json()
    assert me["workspace"]["id"] == str(ws["tenant"])
    with tenant_session(ws["tenant"]) as s:
        actions = s.execute(text("SELECT action FROM identity.audit_log")).scalars().all()
    assert actions == ["auth.sign_in"]


def test_wrong_password_and_unknown_email_look_the_same(client: TestClient) -> None:
    ws = make_workspace()
    bad = client.post("/auth/login", json={"email": email_of(ws["user"]), "password": "nope"})
    unknown = client.post("/auth/login", json={"email": "nobody@example.com",
                                               "password": PASSWORD})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json() == unknown.json()


def test_changes_without_csrf_header_are_refused(client: TestClient) -> None:
    ws = make_workspace()
    client.event_hooks["request"] = []
    r = client.post("/auth/login", json={"email": email_of(ws["user"]), "password": PASSWORD})
    assert r.status_code == 403


def test_magic_link_signs_in_once(client: TestClient, outbox: list[tuple[str, str]]) -> None:
    ws = make_workspace()
    assert client.post("/auth/magic-link", json={"email": email_of(ws["user"])}).status_code == 202
    token = token_from(outbox[0][1])
    peek = client.post("/auth/link/email", json={"token": token, "purpose": "magic_link"})
    assert peek.json() == {"email": email_of(ws["user"])}  # reading doesn't use the link up
    wrong = client.post("/auth/link/email", json={"token": token, "purpose": "password_reset"})
    assert wrong.status_code == 400
    assert client.post("/auth/magic-link/verify", json={"token": token}).status_code == 204
    assert client.get("/me").status_code == 200
    assert client.post("/auth/magic-link/verify", json={"token": token}).status_code == 400


def test_magic_link_for_unknown_email_sends_nothing(
    client: TestClient, outbox: list[tuple[str, str]]
) -> None:
    assert client.post("/auth/magic-link", json={"email": "ghost@example.com"}).status_code == 202
    assert outbox == []


def test_invite_new_user_joins_workspace(client: TestClient, outbox: list[tuple[str, str]]) -> None:
    ws = make_workspace(permissions=("users.manage",))
    client.post("/auth/login", json={"email": email_of(ws["user"]), "password": PASSWORD})
    invitee = f"new-{uuid7()}@example.com"
    r = client.post("/invites", json={"email": invitee, "role_id": str(ws["role"])})
    assert r.status_code == 202
    client.post("/auth/logout")
    token = token_from(outbox[0][1])
    details = client.post("/auth/invite/details", json={"token": token})
    assert details.json() == {"workspace_name": f"ws-{ws['tenant']}", "email": invitee,
                              "has_account": False, "full_name": ""}
    no_profile = client.post("/auth/invite/accept", json={"token": token})
    assert no_profile.status_code == 422  # and the token is still usable:
    r = client.post("/auth/invite/accept", json={"token": token,
                                                 "full_name": "New Person", "password": PASSWORD})
    assert r.status_code == 204
    me = client.get("/me").json()
    assert me["user"]["email"] == invitee
    assert me["workspace"]["id"] == str(ws["tenant"])
    assert me["permissions"] == ["users.manage"]
    assert client.post("/auth/invite/details", json={"token": token}).status_code == 400


def test_existing_user_accepts_invite_in_one_click(
    client: TestClient, outbox: list[tuple[str, str]]
) -> None:
    member = make_workspace()
    admin = make_workspace(permissions=("users.manage",))
    client.post("/auth/login", json={"email": email_of(admin["user"]), "password": PASSWORD})
    client.post("/invites", json={"email": email_of(member["user"]), "role_id": str(admin["role"])})
    client.post("/auth/logout")
    token = token_from(outbox[0][1])
    assert client.post("/auth/invite/details", json={"token": token}).json()["has_account"] is True
    assert client.post("/auth/invite/accept", json={"token": token}).status_code == 204
    me = client.get("/me").json()
    assert me["workspace"]["id"] == str(admin["tenant"])
    assert {w["id"] for w in me["workspaces"]} == {str(member["tenant"]), str(admin["tenant"])}
    client.post("/auth/logout")
    # Their own password still works; the invite didn't change it.
    r = client.post("/auth/login", json={"email": email_of(member["user"]), "password": PASSWORD})
    assert r.status_code == 204


def test_invite_needs_permission_and_own_role(
    client: TestClient, outbox: list[tuple[str, str]]
) -> None:
    a = make_workspace(permissions=("users.manage",))
    b = make_workspace()
    client.post("/auth/login", json={"email": email_of(a["user"]), "password": PASSWORD})
    other_tenants_role = client.post("/invites", json={"email": "x@example.com",
                                                       "role_id": str(b["role"])})
    assert other_tenants_role.status_code == 404
    client.post("/auth/logout")
    client.post("/auth/login", json={"email": email_of(b["user"]), "password": PASSWORD})
    no_permission = client.post("/invites", json={"email": "x@example.com",
                                                  "role_id": str(b["role"])})
    assert no_permission.status_code == 404
    assert outbox == []


def test_agency_user_picks_a_workspace(client: TestClient) -> None:
    a = make_workspace()
    b = make_workspace(email=email_of(a["user"]))
    outsider = make_workspace()
    client.post("/auth/login", json={"email": email_of(a["user"]), "password": PASSWORD})
    me = client.get("/me").json()
    assert me["workspace"] is None
    assert {w["id"] for w in me["workspaces"]} == {str(a["tenant"]), str(b["tenant"])}
    r = client.post("/me/workspace", json={"tenant_id": str(outsider["tenant"])})
    assert r.status_code == 404
    assert client.post("/me/workspace", json={"tenant_id": str(b["tenant"])}).status_code == 204
    assert client.get("/me").json()["workspace"]["id"] == str(b["tenant"])


def test_password_reset_signs_out_other_sessions(
    client: TestClient, outbox: list[tuple[str, str]]
) -> None:
    ws = make_workspace()
    email = email_of(ws["user"])
    with browser() as other_device:
        other_device.post("/auth/login", json={"email": email, "password": PASSWORD})
        client.post("/auth/password-reset", json={"email": email})
        r = client.post("/auth/password-reset/confirm",
                        json={"token": token_from(outbox[0][1]), "password": "a-new-password-1"})
        assert r.status_code == 204
        assert other_device.get("/me").status_code == 401
    assert client.get("/me").status_code == 200


def test_logout_ends_the_session(client: TestClient) -> None:
    ws = make_workspace()
    client.post("/auth/login", json={"email": email_of(ws["user"]), "password": PASSWORD})
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/me").status_code == 401


def test_repeated_failures_are_rate_limited(client: TestClient) -> None:
    ws = make_workspace()
    codes = [client.post("/auth/login", json={"email": email_of(ws["user"]),
                                              "password": "wrong"}).status_code
             for _ in range(service.LOGIN_LIMIT + 1)]
    assert codes[-1] == 429
    assert set(codes[:-1]) == {401}


def _try_login(email: str, password: str, ip: str) -> str:
    try:
        service.login_password(email, password, ip, None)
    except service.AuthError:
        return "denied"
    except service.RateLimited:
        return "limited"
    return "ok"


def test_successful_sign_ins_do_not_count() -> None:
    email = email_of(make_workspace()["user"])
    results = {_try_login(email, PASSWORD, "192.0.2.1") for _ in range(service.LOGIN_LIMIT + 1)}
    assert results == {"ok"}


def test_success_clears_failures() -> None:
    email = email_of(make_workspace()["user"])
    for _ in range(service.LOGIN_LIMIT - 1):
        _try_login(email, "wrong", "192.0.2.2")
    assert _try_login(email, PASSWORD, "192.0.2.2") == "ok"
    assert {_try_login(email, "wrong", "192.0.2.2")
            for _ in range(service.LOGIN_LIMIT)} == {"denied"}


def test_failures_from_one_ip_do_not_lock_out_another() -> None:
    email = email_of(make_workspace()["user"])
    for _ in range(service.LOGIN_LIMIT + 1):
        _try_login(email, "wrong", "198.51.100.7")
    assert _try_login(email, PASSWORD, "198.51.100.7") == "limited"
    assert _try_login(email, PASSWORD, "203.0.113.9") == "ok"


def test_one_ip_is_limited_across_many_emails() -> None:
    ip = f"2001:db8::{uuid7().hex[-4:]}"
    results = [_try_login(f"{uuid7()}@example.com", "wrong", ip)
               for _ in range(service.LOGIN_IP_LIMIT + 1)]
    assert results[-1] == "limited"
    assert set(results[:-1]) == {"denied"}


def test_deactivated_member_loses_the_workspace(client: TestClient) -> None:
    ws = make_workspace(permissions=("users.manage",))
    client.post("/auth/login", json={"email": email_of(ws["user"]), "password": PASSWORD})
    with tenant_session(ws["tenant"]) as s:
        s.execute(text("UPDATE identity.memberships SET status = 'deactivated'"
                       " WHERE user_id = :u"), {"u": ws["user"]})
    current = service.resolve_session(client.cookies["session"])
    assert current is not None
    assert current.tenant_id is None
    me = client.get("/me").json()
    assert me["workspace"] is None
    assert me["permissions"] == []


def test_new_workspace_has_built_in_roles_and_admin_can_join(
    client: TestClient, outbox: list[tuple[str, str]]
) -> None:
    admin = f"admin-{uuid7()}@example.com"
    tenant = service.create_workspace("Acme", f"acme-{uuid7()}", "us", "America/New_York",
                                      "USD", admin)
    with tenant_session(tenant) as s:
        keys = s.execute(text("SELECT system_key FROM identity.roles")).scalars().all()
    assert sorted(keys) == sorted(service.BUILT_IN_ROLES)
    r = client.post("/auth/invite/accept", json={"token": token_from(outbox[0][1]),
                                                 "full_name": "Admin", "password": PASSWORD})
    assert r.status_code == 204
    me = client.get("/me").json()
    assert me["workspace"]["id"] == str(tenant)
    assert "users.manage" in me["permissions"]
