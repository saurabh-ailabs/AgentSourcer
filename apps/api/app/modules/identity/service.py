"""Identity: sign-in, sessions, invites, workspaces. The only public entry point of the module."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from redis import Redis
from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core.config import settings
from app.core.db import engine
from app.core.mail import send_email
from app.core.tenant import tenant_session
from app.modules.identity.schemas import InviteDetails, LinkEmail, Me, User, Workspace

SESSION_TTL = timedelta(days=14)
TOKEN_TTL = {
    "magic_link": timedelta(minutes=15),  # ARCHITECTURE §10.1
    "password_reset": timedelta(hours=1),
    "invite": timedelta(days=7),
}
LOGIN_LIMIT = 10  # failed sign-ins per email + IP per window
LOGIN_IP_LIMIT = 50  # failed sign-ins per IP, across all emails, per window
REQUEST_LIMIT = 5  # emails sent per address per window
LIMIT_WINDOW_S = 15 * 60

_hasher = PasswordHasher()  # Argon2id
# Verified against when the email is unknown, so timing does not reveal which emails exist.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))
_redis = Redis.from_url(settings.redis_url)


class AuthError(Exception):
    """Deliberately vague: never says whether the email exists."""


class RateLimited(Exception):
    pass


class Forbidden(Exception):
    pass


class ProfileRequired(Exception):
    """A new account must set a name and password when accepting an invite."""


@dataclass(frozen=True)
class CurrentSession:
    session_id: UUID
    user_id: UUID
    tenant_id: UUID | None


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def _limit_key(kind: str, value: str) -> str:
    # Key holds a hash, not the email or IP (no personal data in Redis keys).
    return f"auth:{kind}:{_digest(value.lower()).hex()}"


def _limit(kind: str, email: str, limit: int) -> None:
    key = _limit_key(kind, email)
    count = _redis.incr(key)
    if count == 1:
        _redis.expire(key, LIMIT_WINDOW_S)
    if int(count) > limit:
        raise RateLimited


def _over_limit(key: str, limit: int) -> bool:
    return int(_redis.get(key) or 0) >= limit


def _count_failure(key: str) -> None:
    if _redis.incr(key) == 1:
        _redis.expire(key, LIMIT_WINDOW_S)


def _user_by_email(s: Session, email: str) -> Any:
    return s.execute(
        text("SELECT id, email, full_name, password_hash, status FROM identity.users"
             " WHERE email = :e"),
        {"e": email},
    ).first()


def _workspaces(s: Session, user_id: UUID) -> list[Workspace]:
    rows = s.execute(
        text("SELECT * FROM identity.user_workspaces(:u)"), {"u": user_id}
    ).mappings()
    return [Workspace(id=r["tenant_id"], name=r["name"], slug=r["slug"],
                      theme_key=r["theme_key"]) for r in rows]


def _audit_sign_in(tenant_id: UUID, user_id: UUID, ip: str | None) -> None:
    with tenant_session(tenant_id) as s:
        s.execute(
            text("INSERT INTO identity.audit_log (tenant_id, actor_type, actor_id, action, ip)"
                 " VALUES (:t, 'user', :u, 'auth.sign_in', :ip)"),
            {"t": tenant_id, "u": user_id, "ip": ip},
        )


def _start_session(user_id: UUID, ip: str | None, user_agent: str | None,
                   tenant_id: UUID | None = None) -> str:
    """Creates a session and returns its token (the cookie value). Picks the workspace
    automatically when the user has exactly one."""
    token = secrets.token_urlsafe(32)
    with Session(engine) as s, s.begin():
        if tenant_id is None:
            spaces = _workspaces(s, user_id)
            tenant_id = spaces[0].id if len(spaces) == 1 else None
        s.execute(
            text("INSERT INTO identity.sessions (id, user_id, active_tenant_id, token_hash,"
                 " expires_at, ip, user_agent) VALUES (:id, :u, :t, :h, now() + :ttl, :ip, :ua)"),
            {"id": uuid7(), "u": user_id, "t": tenant_id, "h": _digest(token),
             "ttl": SESSION_TTL, "ip": ip, "ua": (user_agent or "")[:300]},
        )
        s.execute(text("UPDATE identity.users SET last_login_at = now() WHERE id = :u"),
                  {"u": user_id})
    if tenant_id:
        _audit_sign_in(tenant_id, user_id, ip)
    return token


def _issue_token(s: Session, user_id: UUID, purpose: str,
                 invite_tenant_id: UUID | None = None) -> str:
    token = secrets.token_urlsafe(32)
    s.execute(
        text("INSERT INTO identity.auth_tokens (id, user_id, purpose, token_hash, expires_at,"
             " invite_tenant_id) VALUES (:id, :u, :p, :h, now() + :ttl, :t)"),
        {"id": uuid7(), "u": user_id, "p": purpose, "h": _digest(token),
         "ttl": TOKEN_TTL[purpose], "t": invite_tenant_id},
    )
    return token


def _use_token(s: Session, token: str, purpose: str) -> Any:
    """Marks a valid, unused, unexpired token as used and returns its row. Single use."""
    row = s.execute(
        text("UPDATE identity.auth_tokens SET used_at = now()"
             " WHERE token_hash = :h AND purpose = :p AND used_at IS NULL"
             " AND expires_at > now() RETURNING user_id, invite_tenant_id"),
        {"h": _digest(token), "p": purpose},
    ).first()
    if row is None:
        raise AuthError
    return row


# --- Sign-in -----------------------------------------------------------------------------

def login_password(email: str, password: str, ip: str | None, user_agent: str | None) -> str:
    # Only failures count. Per email + IP, so someone elsewhere can't lock the user out;
    # and per IP across all emails, so one IP can't try many accounts.
    ip_key = _limit_key("login-ip", ip or "unknown")
    pair_key = _limit_key("login", f"{email}|{ip or 'unknown'}")
    if _over_limit(ip_key, LOGIN_IP_LIMIT) or _over_limit(pair_key, LOGIN_LIMIT):
        raise RateLimited
    with Session(engine) as s:
        user = _user_by_email(s, email)
    try:
        _hasher.verify(user.password_hash if user and user.password_hash else _DUMMY_HASH,
                       password)
        if user is None or user.password_hash is None or user.status != "active":
            raise AuthError
    except (VerificationError, AuthError):
        _count_failure(ip_key)
        _count_failure(pair_key)
        raise AuthError from None
    _redis.delete(pair_key)
    if _hasher.check_needs_rehash(user.password_hash):
        with Session(engine) as s, s.begin():
            s.execute(text("UPDATE identity.users SET password_hash = :h WHERE id = :u"),
                      {"h": _hasher.hash(password), "u": user.id})
    return _start_session(user.id, ip, user_agent)


def request_magic_link(email: str) -> None:
    """Always succeeds from the caller's view; emails only active users."""
    _limit("email", email, REQUEST_LIMIT)
    with Session(engine) as s, s.begin():
        user = _user_by_email(s, email)
        if user is None or user.status != "active":
            return
        token = _issue_token(s, user.id, "magic_link")
    send_email(user.email, "Your sign-in link",
               f"Sign in: {settings.web_url}/auth/magic?token={token}\n\n"
               "The link works once and expires in 15 minutes. "
               "If you didn't ask for it, ignore this email.")


def login_magic_link(token: str, ip: str | None, user_agent: str | None) -> str:
    with Session(engine) as s, s.begin():
        row = _use_token(s, token, "magic_link")
        status = s.execute(text("SELECT status FROM identity.users WHERE id = :u"),
                           {"u": row.user_id}).scalar_one()
    if status != "active":
        raise AuthError
    return _start_session(row.user_id, ip, user_agent)


def request_password_reset(email: str) -> None:
    _limit("email", email, REQUEST_LIMIT)
    with Session(engine) as s, s.begin():
        user = _user_by_email(s, email)
        if user is None or user.status != "active":
            return
        token = _issue_token(s, user.id, "password_reset")
    send_email(user.email, "Reset your password",
               f"Choose a new password: {settings.web_url}/auth/reset?token={token}\n\n"
               "The link works once and expires in 1 hour. "
               "If you didn't ask for it, ignore this email.")


def reset_password(token: str, password: str, ip: str | None, user_agent: str | None) -> str:
    with Session(engine) as s, s.begin():
        row = _use_token(s, token, "password_reset")
        s.execute(text("UPDATE identity.users SET password_hash = :h, updated_at = now()"
                       " WHERE id = :u AND status = 'active'"),
                  {"h": _hasher.hash(password), "u": row.user_id})
        # A reset signs out every other device.
        s.execute(text("UPDATE identity.sessions SET revoked_at = now()"
                       " WHERE user_id = :u AND revoked_at IS NULL"), {"u": row.user_id})
    return _start_session(row.user_id, ip, user_agent)


# --- Invites -----------------------------------------------------------------------------

def has_permission(current: CurrentSession, permission: str) -> bool:
    if current.tenant_id is None:
        return False
    with tenant_session(current.tenant_id) as s:
        return bool(s.execute(
            text("SELECT :p = ANY(r.permissions) FROM identity.memberships m"
                 " JOIN identity.roles r ON r.tenant_id = m.tenant_id AND r.id = m.role_id"
                 " WHERE m.user_id = :u AND m.status = 'active'"),
            {"p": permission, "u": current.user_id},
        ).scalar())


def invite_user(current: CurrentSession, email: str, role_id: UUID) -> None:
    if current.tenant_id is None or not has_permission(current, "users.manage"):
        raise Forbidden
    tenant_id = current.tenant_id
    with tenant_session(tenant_id) as s:
        if s.execute(text("SELECT 1 FROM identity.roles WHERE id = :r"),
                     {"r": role_id}).first() is None:
            raise Forbidden  # role not in this workspace
        user = _user_by_email(s, email)
        if user is None:
            user_id = uuid7()
            s.execute(text("INSERT INTO identity.users (id, email, full_name, status)"
                           " VALUES (:id, :e, '', 'invited')"), {"id": user_id, "e": email})
        else:
            user_id = user.id
        s.execute(
            text("INSERT INTO identity.memberships (id, tenant_id, user_id, role_id, status,"
                 " invited_by) VALUES (:id, :t, :u, :r, 'invited', :by)"
                 " ON CONFLICT (tenant_id, user_id) DO UPDATE SET role_id = EXCLUDED.role_id"
                 " WHERE identity.memberships.status = 'invited'"),
            {"id": uuid7(), "t": tenant_id, "u": user_id, "r": role_id, "by": current.user_id},
        )
        token = _issue_token(s, user_id, "invite", invite_tenant_id=tenant_id)
        name = s.execute(text("SELECT name FROM identity.tenants WHERE id = :t"),
                         {"t": tenant_id}).scalar_one()
    send_email(email, f"You're invited to {name}",
               f"Join {name}: {settings.web_url}/auth/invite?token={token}\n\n"
               "The link expires in 7 days.")


def link_email(token: str, purpose: str) -> LinkEmail:
    """Whose sign-in or reset link this is, so a page can warn when someone else is signed in.
    Reads only: the token stays usable. Holding the link already proves access to that inbox."""
    with Session(engine) as s:
        email = s.execute(
            text("SELECT u.email FROM identity.auth_tokens t"
                 " JOIN identity.users u ON u.id = t.user_id"
                 " WHERE t.token_hash = :h AND t.purpose = :p AND t.used_at IS NULL"
                 " AND t.expires_at > now()"),
            {"h": _digest(token), "p": purpose},
        ).scalar()
    if email is None:
        raise AuthError
    return LinkEmail(email=email)


def invite_details(token: str) -> InviteDetails:
    """What an invite is for, so the page can say so. Reads only: the token stays usable."""
    with Session(engine) as s:
        row = s.execute(
            text("SELECT t.invite_tenant_id, u.email, u.status FROM identity.auth_tokens t"
                 " JOIN identity.users u ON u.id = t.user_id"
                 " WHERE t.token_hash = :h AND t.purpose = 'invite' AND t.used_at IS NULL"
                 " AND t.expires_at > now()"),
            {"h": _digest(token)},
        ).first()
    if row is None:
        raise AuthError
    with tenant_session(row.invite_tenant_id) as s:
        name = s.execute(text("SELECT name FROM identity.tenants WHERE id = :t"),
                         {"t": row.invite_tenant_id}).scalar_one()
    return InviteDetails(workspace_name=name, email=row.email, has_account=row.status != "invited")


def accept_invite(token: str, full_name: str | None, password: str | None, ip: str | None,
                  user_agent: str | None) -> str:
    with Session(engine) as s, s.begin():
        row = _use_token(s, token, "invite")
        status = s.execute(text("SELECT status FROM identity.users WHERE id = :u"),
                           {"u": row.user_id}).scalar_one()
        # Only a new account sets a name and password; an existing user keeps theirs.
        if status == "invited":
            if not full_name or not password:
                raise ProfileRequired  # rolls back, so the token stays usable
            s.execute(
                text("UPDATE identity.users SET full_name = :n, password_hash = :h,"
                     " status = 'active', updated_at = now() WHERE id = :u"),
                {"n": full_name, "h": _hasher.hash(password), "u": row.user_id},
            )
    tenant_id: UUID = row.invite_tenant_id  # from our own token row, never from the request
    with tenant_session(tenant_id) as s:
        s.execute(text("UPDATE identity.memberships SET status = 'active', joined_at = now()"
                       " WHERE user_id = :u AND status = 'invited'"), {"u": row.user_id})
    return _start_session(row.user_id, ip, user_agent, tenant_id=tenant_id)


# --- Sessions ----------------------------------------------------------------------------

def resolve_session(token: str) -> CurrentSession | None:
    with Session(engine) as s:
        row = s.execute(
            # The workspace counts only while the membership and tenant are active.
            text("SELECT s.id, s.user_id, CASE WHEN s.active_tenant_id IN"
                 " (SELECT tenant_id FROM identity.user_workspaces(s.user_id))"
                 " THEN s.active_tenant_id END AS active_tenant_id FROM identity.sessions s"
                 " JOIN identity.users u ON u.id = s.user_id"
                 " WHERE s.token_hash = :h AND s.revoked_at IS NULL"
                 " AND s.expires_at > now() AND u.status = 'active'"),
            {"h": _digest(token)},
        ).first()
    return CurrentSession(row.id, row.user_id, row.active_tenant_id) if row else None


def logout(current: CurrentSession) -> None:
    with Session(engine) as s, s.begin():
        s.execute(text("UPDATE identity.sessions SET revoked_at = now() WHERE id = :id"),
                  {"id": current.session_id})


def switch_workspace(current: CurrentSession, tenant_id: UUID, ip: str | None,
                     user_agent: str | None) -> str:
    """New session per workspace (switching tenant issues a new session, ARCHITECTURE).

    Only to a workspace the user belongs to.
    """
    with Session(engine) as s:
        if tenant_id not in {w.id for w in _workspaces(s, current.user_id)}:
            raise Forbidden
    logout(current)
    return _start_session(current.user_id, ip, user_agent, tenant_id=tenant_id)


def get_me(current: CurrentSession) -> Me:
    with Session(engine) as s:
        u = s.execute(text("SELECT id, email, full_name FROM identity.users WHERE id = :u"),
                      {"u": current.user_id}).one()
        spaces = _workspaces(s, current.user_id)
    workspace = next((w for w in spaces if w.id == current.tenant_id), None)
    permissions: list[str] = []
    if workspace:
        with tenant_session(workspace.id) as s:
            permissions = s.execute(
                text("SELECT r.permissions FROM identity.memberships m JOIN identity.roles r"
                     " ON r.tenant_id = m.tenant_id AND r.id = m.role_id"
                     " WHERE m.user_id = :u AND m.status = 'active'"),
                {"u": current.user_id},
            ).scalar_one_or_none() or []
    return Me(user=User(id=u.id, email=u.email, full_name=u.full_name), workspace=workspace,
              permissions=permissions, workspaces=spaces)


# --- Workspaces --------------------------------------------------------------------------

_VIEW = ["candidates.view", "dashboards.view"]
_RECRUIT = ["processes.edit", "events.edit", "jobs.edit", "sourcing.run", "pipeline.move",
            "feedback.give", "contacts.view", "comms.send", *_VIEW]
# Defaults from PRD §3.2 / DATA_MODEL A.6. Copied into each workspace, so a tenant can edit
# its own (including Hiring Manager access) without affecting others.
BUILT_IN_ROLES: dict[str, tuple[str, str, list[str]]] = {
    "tenant_admin": ("Tenant admin", "tenant", [
        "users.manage", "roles.manage", "billing.manage", "bu.manage", "teams.manage",
        "salary.view", "data.export", "audit.view", "careers.manage", "integrations.manage",
        *_RECRUIT]),
    "recruitment_lead": ("Recruitment lead", "bu", [
        "bu.manage", "teams.manage", "salary.view", "data.export", *_RECRUIT]),
    "recruiter": ("Recruiter", "team", _RECRUIT),
    "hiring_manager": ("Hiring manager", "own_assigned",
                       ["pipeline.move", "feedback.give", *_VIEW]),
    "viewer": ("Viewer", "tenant", _VIEW),
}


def create_workspace(name: str, slug: str, region: str, timezone: str, currency: str,
                     admin_email: str) -> UUID:
    """Platform-admin action: a workspace, its built-in roles, and an invite for its first
    admin (the invite email starts onboarding, PRD §5.2). Returns the tenant id."""
    tenant_id = uuid7()
    with tenant_session(tenant_id) as s:
        s.execute(
            text("INSERT INTO identity.tenants (id, name, slug, region, default_timezone,"
                 " default_currency) VALUES (:id, :n, :slug, :r, :tz, :c)"),
            {"id": tenant_id, "n": name, "slug": slug, "r": region, "tz": timezone,
             "c": currency},
        )
        for key, (role_name, scope, permissions) in BUILT_IN_ROLES.items():
            s.execute(
                text("INSERT INTO identity.roles (id, tenant_id, name, system_key, permissions,"
                     " scope) VALUES (:id, :t, :n, :k, :p, :s)"),
                {"id": uuid7(), "t": tenant_id, "n": role_name, "k": key,
                 "p": sorted(set(permissions)), "s": scope},
            )
        admin_role = s.execute(
            text("SELECT id FROM identity.roles WHERE system_key = 'tenant_admin'")
        ).scalar_one()
        user = _user_by_email(s, admin_email)
        user_id = user.id if user else uuid7()
        if user is None:
            s.execute(text("INSERT INTO identity.users (id, email, full_name, status)"
                           " VALUES (:id, :e, '', 'invited')"), {"id": user_id, "e": admin_email})
        s.execute(text("INSERT INTO identity.memberships (id, tenant_id, user_id, role_id, status)"
                       " VALUES (:id, :t, :u, :r, 'invited')"),
                  {"id": uuid7(), "t": tenant_id, "u": user_id, "r": admin_role})
        token = _issue_token(s, user_id, "invite", invite_tenant_id=tenant_id)
    send_email(admin_email, f"Your workspace {name} is ready",
               f"Set up {name}: {settings.web_url}/auth/invite?token={token}\n\n"
               "The link expires in 7 days.")
    return tenant_id
