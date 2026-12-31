"""Identity: sign-in, sessions, invites, workspaces. The only public entry point of the module."""

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from redis import Redis
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core.config import settings
from app.core.db import engine
from app.core.mail import send_email
from app.core.tenant import tenant_session
from app.modules.identity.schemas import (
    AuditEntry,
    BusinessUnit,
    BusinessUnitIn,
    Invite,
    InviteDetails,
    LinkEmail,
    Me,
    Member,
    MemberUpdate,
    PlatformTenant,
    Profile,
    ProfileUpdate,
    Role,
    RoleIn,
    Scope,
    Team,
    TeamIn,
    User,
    Workspace,
)
from app.modules.taxonomy import service as taxonomy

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


class NotFound(Exception):
    pass


class Conflict(Exception):
    """The change breaks a rule; the message is a short key the web app turns into text."""


class ProfileRequired(Exception):
    """A new account must set a name and password when accepting an invite."""


@dataclass(frozen=True)
class CurrentSession:
    session_id: UUID
    user_id: UUID
    tenant_id: UUID | None
    platform: bool = False  # in this tenant as platform admin (PRD §5.1): audited per request


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def _limit_key(kind: str, value: str) -> str:
    # Key holds a hash, not the email or IP (no personal data in Redis keys).
    return f"auth:{kind}:{_digest(value.lower()).hex()}"


def _bump(key: str) -> int:
    """Counts one more in a 15-minute window. Count and expiry go in one round trip, so a
    crash between them can't leave a counter that never expires (a permanent lock-out)."""
    pipe = _redis.pipeline()
    pipe.incr(key)
    pipe.expire(key, LIMIT_WINDOW_S, nx=True)
    return int(pipe.execute()[0])


def _limit(kind: str, email: str, limit: int) -> None:
    if _bump(_limit_key(kind, email)) > limit:
        raise RateLimited


def _over_limit(key: str, limit: int) -> bool:
    return int(_redis.get(key) or 0) >= limit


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
                      theme_key=r["theme_key"], via_platform=r["via_platform"]) for r in rows]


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
            spaces = [w for w in _workspaces(s, user_id) if not w.via_platform]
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
        _bump(ip_key)
        _bump(pair_key)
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


def invite_user(current: CurrentSession, body: Invite) -> None:
    tenant_id = _tenant(current, "users.manage")
    _check_place(body.place_id)
    with tenant_session(tenant_id) as s:
        if body.bu_id and s.execute(text("SELECT 1 FROM identity.business_units WHERE id = :b"),
                                    {"b": body.bu_id}).first() is None:
            raise NotFound
        _check_grant(s, current, body.role_id)
        _check_member_reach(s, current, body.bu_id)
        user = _user_by_email(s, body.email)
        if user is None:
            user_id = uuid7()
            s.execute(text("INSERT INTO identity.users (id, email, full_name, status)"
                           " VALUES (:id, :e, :n, 'invited')"),
                      {"id": user_id, "e": body.email, "n": (body.full_name or "").strip()})
        else:
            user_id = user.id
            if s.execute(text("SELECT 1 FROM identity.memberships WHERE user_id = :u"
                              " AND status <> 'invited'"), {"u": user_id}).first():
                raise Conflict("already_member")
        # Sending again to someone still invited refreshes their role and location.
        s.execute(
            text("INSERT INTO identity.memberships (id, tenant_id, user_id, role_id, status,"
                 " invited_by, number, place_id, timezone, bu_id)"
                 " VALUES (:id, :t, :u, :r, 'invited', :by, :num, :p, :tz, :b)"
                 " ON CONFLICT (tenant_id, user_id) DO UPDATE SET role_id = EXCLUDED.role_id,"
                 " place_id = EXCLUDED.place_id, timezone = EXCLUDED.timezone,"
                 " bu_id = EXCLUDED.bu_id"),
            {"id": uuid7(), "t": tenant_id, "u": user_id, "r": body.role_id,
             "by": current.user_id, "num": _next_number(s, tenant_id), "p": body.place_id,
             "tz": body.timezone, "b": body.bu_id},
        )
        token = _issue_token(s, user_id, "invite", invite_tenant_id=tenant_id)
        name = s.execute(text("SELECT name FROM identity.tenants WHERE id = :t"),
                         {"t": tenant_id}).scalar_one()
    send_email(body.email, f"You're invited to {name}",
               f"Join {name}: {settings.web_url}/auth/invite?token={token}\n\n"
               "The link expires in 7 days.")


_SCOPE_RANK = {"own_assigned": 0, "team": 1, "bu": 2, "tenant": 3}


def _check_grant(s: Session, current: CurrentSession, role_id: UUID) -> None:
    """Someone managing people hands out only a role within their own: no permission they
    don't hold, no wider data scope. Otherwise "manage people" would mean "become admin"."""
    target = s.execute(text("SELECT permissions, scope FROM identity.roles WHERE id = :r"),
                       {"r": role_id}).first()
    if target is None:
        raise NotFound  # role not in this workspace
    mine = s.execute(text("SELECT r.permissions, r.scope FROM identity.memberships m"
                          " JOIN identity.roles r ON r.tenant_id = m.tenant_id AND r.id = m.role_id"
                          " WHERE m.user_id = :u AND m.status = 'active'"),
                     {"u": current.user_id}).one()
    if "roles.manage" in mine.permissions:
        return  # they can already give themselves any permission by editing roles
    if (not set(target.permissions) <= set(mine.permissions)
            or _SCOPE_RANK[target.scope] > _SCOPE_RANK[mine.scope]):
        raise Forbidden


def _check_member_reach(s: Session, current: CurrentSession, bu_id: UUID | None) -> None:
    """A person's business unit must be inside the manager's data access (PRD §3.2)."""
    if not _access(s, current.user_id).reaches_bu(bu_id):
        raise Forbidden


def _next_number(s: Session, tenant_id: UUID) -> int:
    """Next readable member number in a workspace. The lock serialises concurrent invites."""
    s.execute(text("SELECT pg_advisory_xact_lock(hashtext('member_number:' || :t))"),
              {"t": str(tenant_id)})
    return int(s.execute(text("SELECT coalesce(max(number), 0) + 1 FROM identity.memberships"
                              )).scalar_one())


def _check_place(place_id: int | None) -> None:
    if place_id is not None and not taxonomy.get_places([place_id]):
        raise NotFound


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
            text("SELECT t.invite_tenant_id, u.email, u.status, u.full_name"
                 " FROM identity.auth_tokens t"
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
    return InviteDetails(workspace_name=name, email=row.email, has_account=row.status != "invited",
                         full_name=row.full_name)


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
            text("SELECT s.id, s.user_id, w.tenant_id AS active_tenant_id,"
                 " coalesce(w.via_platform, false) AS via_platform FROM identity.sessions s"
                 " JOIN identity.users u ON u.id = s.user_id"
                 " LEFT JOIN LATERAL identity.user_workspaces(s.user_id) w"
                 " ON w.tenant_id = s.active_tenant_id"
                 " WHERE s.token_hash = :h AND s.revoked_at IS NULL"
                 " AND s.expires_at > now() AND u.status = 'active'"),
            {"h": _digest(token)},
        ).first()
    return (CurrentSession(row.id, row.user_id, row.active_tenant_id, row.via_platform)
            if row else None)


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
        if tenant_id not in {w.id for w in _workspaces(s, current.user_id) if not w.via_platform}:
            raise Forbidden  # a platform admin enters other tenants through open_tenant
    logout(current)
    return _start_session(current.user_id, ip, user_agent, tenant_id=tenant_id)


def get_me(current: CurrentSession) -> Me:
    with Session(engine) as s:
        u = s.execute(text("SELECT id, email, full_name FROM identity.users WHERE id = :u"),
                      {"u": current.user_id}).one()
        spaces = _workspaces(s, current.user_id)
    workspace = next((w for w in spaces if w.id == current.tenant_id), None)
    permissions: list[str] = []
    profile = None
    if workspace:
        with tenant_session(workspace.id) as s:
            m = s.execute(
                text("SELECT r.permissions, m.number, m.place_id, m.timezone"
                     " FROM identity.memberships m JOIN identity.roles r"
                     " ON r.tenant_id = m.tenant_id AND r.id = m.role_id"
                     " WHERE m.user_id = :u AND m.status = 'active'"),
                {"u": current.user_id},
            ).first()
        if m:
            permissions = m.permissions
            places = taxonomy.get_places([m.place_id] if m.place_id else [])
            with tenant_session(workspace.id) as s:
                reach = _access(s, current.user_id)
            profile = Profile(number=m.number, place=places.get(m.place_id),
                              timezone=m.timezone, scope=reach.scope,
                              reach_bu_ids=sorted(reach.bu_ids))
    return Me(user=User(id=u.id, email=u.email, full_name=u.full_name), workspace=workspace,
              profile=profile, permissions=permissions,
              workspaces=[w for w in spaces if not w.via_platform],
              platform_admin=is_platform_admin(current.user_id), platform_access=current.platform)


def update_profile(current: CurrentSession, body: ProfileUpdate) -> None:
    """Your own name (whole account) and location (this workspace)."""
    tenant_id = _tenant(current)
    _check_place(body.place_id)
    with Session(engine) as s, s.begin():
        s.execute(text("UPDATE identity.users SET full_name = :n, updated_at = now()"
                       " WHERE id = :u"), {"n": body.full_name.strip(), "u": current.user_id})
    with tenant_session(tenant_id) as s:
        s.execute(text("UPDATE identity.memberships SET place_id = :p, timezone = :tz"
                       " WHERE user_id = :u"),
                  {"p": body.place_id, "tz": body.timezone, "u": current.user_id})


# --- Workspaces --------------------------------------------------------------------------

# DATA_MODEL A.6. Custom roles may use only these.
ALL_PERMISSIONS = frozenset({
    "users.manage", "roles.manage", "billing.manage", "bu.manage", "teams.manage",
    "processes.edit", "events.edit", "jobs.edit", "sourcing.run", "pipeline.move",
    "feedback.give", "candidates.view", "dashboards.view", "contacts.view", "salary.view",
    "data.export", "audit.view", "careers.manage", "integrations.manage", "comms.send",
})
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
        s.execute(text("INSERT INTO identity.memberships (id, tenant_id, user_id, role_id, status,"
                       " number) VALUES (:id, :t, :u, :r, 'invited', 1)"),
                  {"id": uuid7(), "t": tenant_id, "u": user_id, "r": admin_role})
        token = _issue_token(s, user_id, "invite", invite_tenant_id=tenant_id)
    send_email(admin_email, f"Your workspace {name} is ready",
               f"Set up {name}: {settings.web_url}/auth/invite?token={token}\n\n"
               "The link expires in 7 days.")
    return tenant_id


# --- Organisation: members, business units, teams (PRD §5.3–5.5) ------------------------
# Lists are open to every member (pickers need them). A change needs the permission AND
# the item inside the member's data access (their role's scope, PRD §3.2).


@dataclass(frozen=True)
class Access:
    """What a member can reach, from their role's data scope (PRD §3.2). Every module
    that lists or changes scoped records (business units, teams; jobs and events later)
    asks this, so narrowing a role takes effect everywhere at once."""

    scope: Scope
    user_id: UUID
    bu_ids: frozenset[UUID]  # business units in reach (scope bu or team)
    team_ids: frozenset[UUID]  # teams the member is in
    home_bu_ids: frozenset[UUID] = frozenset()  # their own unit and its parent, any scope

    def reaches_bu(self, bu_id: UUID | None) -> bool:
        return self.scope == "tenant" or (bu_id is not None and bu_id in self.bu_ids)

    def reaches_team(self, team_id: UUID | None, bu_id: UUID | None) -> bool:
        if self.scope == "tenant":
            return True
        if self.scope == "bu":
            return bu_id is not None and bu_id in self.bu_ids
        return self.scope == "team" and team_id is not None and team_id in self.team_ids


def _access(s: Session, user_id: UUID) -> Access:
    row = s.execute(text("SELECT r.scope, m.bu_id FROM identity.memberships m"
                         " JOIN identity.roles r ON r.tenant_id = m.tenant_id AND r.id = m.role_id"
                         " WHERE m.user_id = :u AND m.status = 'active'"), {"u": user_id}).first()
    if row is None:
        return Access("own_assigned", user_id, frozenset(), frozenset())
    # Something shared with "Engineering" is seen by people in Engineering and its sub-units.
    home: set[UUID] = set()
    if row.bu_id:
        home = set(s.execute(text("SELECT id FROM identity.business_units WHERE id = :b UNION"
                                  " SELECT parent_id FROM identity.business_units"
                                  " WHERE id = :b AND parent_id IS NOT NULL"),
                             {"b": row.bu_id}).scalars())
    teams = s.execute(text("SELECT t.id, t.bu_id FROM identity.teams t JOIN identity.team_members"
                           " tm ON tm.team_id = t.id WHERE tm.user_id = :u"), {"u": user_id}).all()
    bus: set[UUID] = set()
    if row.scope == "bu" and row.bu_id:
        # Their unit and, for a top-level unit, its sub-units.
        bus = set(s.execute(text("SELECT id FROM identity.business_units"
                                 " WHERE id = :b OR parent_id = :b"), {"b": row.bu_id}).scalars())
    elif row.scope == "team":
        bus = {t.bu_id for t in teams if t.bu_id}
    return Access(row.scope, user_id, frozenset(bus), frozenset(t.id for t in teams),
                  frozenset(home))


def access(current: CurrentSession) -> Access:
    with tenant_session(_tenant(current)) as s:
        return _access(s, current.user_id)


def _can(s: Session, current: CurrentSession, permission: str) -> Access | None:
    """The member's access if they hold the permission, else None."""
    return _access(s, current.user_id) if has_permission(current, permission) else None

def _tenant(current: CurrentSession, permission: str | None = None) -> UUID:
    if current.tenant_id is None or (permission and not has_permission(current, permission)):
        raise Forbidden
    return current.tenant_id


def tenant_region(s: Session) -> str:
    """The workspace's region (a country code such as "in"), in the caller's tenant session."""
    return str(s.execute(text("SELECT region FROM identity.tenants")).scalar_one())



def tenant_slug(s: Session) -> str:
    """The workspace's slug (its careers address), in the caller's tenant session."""
    return str(s.execute(text("SELECT slug FROM identity.tenants")).scalar_one())

def tenant_active(s: Session) -> bool:
    """False for a paused or closed workspace, in the caller's tenant session."""
    return s.execute(text("SELECT status FROM identity.tenants")).scalar() == "active"


def tenant_name(s: Session) -> str:
    """The workspace's name, in the caller's tenant session."""
    return str(s.execute(text("SELECT name FROM identity.tenants")).scalar_one())


def contact_rule(s: Session) -> tuple[str, int]:
    """(warn | block, days) for outreach to a candidate someone else emailed (PRD §6.8)."""
    r = s.execute(text("SELECT clash_rule, clash_block_days FROM identity.tenants")).one()
    return r.clash_rule, r.clash_block_days


def set_contact_rule(current: CurrentSession, rule: str, days: int) -> None:
    """Workspace admins (people who manage members) choose it, like the duplicate rules."""
    with tenant_session(_tenant(current, "users.manage")) as s:
        s.execute(text("UPDATE identity.tenants SET clash_rule = :r, clash_block_days = :d"),
                  {"r": rule, "d": days})
        audit(s, current, "tenant.contact_rule_changed", "tenant", _tenant(current),
              {"rule": rule, "days": str(days)})


def names(s: Session, user_ids: list[UUID]) -> dict[UUID, str]:
    """Display names for user ids (name, else email), in the caller's session."""
    rows = s.execute(text("SELECT id, coalesce(nullif(full_name, ''), email) AS name"
                          " FROM identity.users WHERE id = ANY(:ids)"), {"ids": user_ids}).all()
    return {r.id: r.name for r in rows}


def emails(s: Session, user_ids: list[UUID]) -> dict[UUID, str]:
    """Sign-in emails for user ids, in the caller's session (for notification emails)."""
    rows = s.execute(text("SELECT id, email FROM identity.users WHERE id = ANY(:ids)"
                          " AND status = 'active'"), {"ids": user_ids}).all()
    return {r.id: r.email for r in rows}


def holders(s: Session, permission: str) -> list[UUID]:
    """Active members of the session's workspace whose role has this permission."""
    return list(s.execute(text(
        "SELECT m.user_id FROM identity.memberships m JOIN identity.roles r ON r.id = m.role_id"
        " WHERE m.status = 'active' AND NOT m.via_platform AND :p = ANY(r.permissions)"),
        {"p": permission}).scalars())


def object_history(s: Session, object_type: str, object_id: UUID) -> list[AuditEntry]:
    """Audit rows for one object, oldest first, in the caller's tenant session."""
    rows = s.execute(text(
        "SELECT a.created_at, a.action, a.metadata, coalesce(nullif(u.full_name, ''), u.email,"
        " '') AS actor FROM identity.audit_log a LEFT JOIN identity.users u ON u.id = a.actor_id"
        " WHERE a.object_type = :ot AND a.object_id = :oid ORDER BY a.id"),
        {"ot": object_type, "oid": object_id}).all()
    return [AuditEntry(at=r.created_at, actor_name=r.actor, action=r.action,
                       metadata={k: str(v) for k, v in r.metadata.items()}) for r in rows]


def audit(s: Session, current: CurrentSession, action: str, object_type: str,
          object_id: UUID, metadata: dict[str, str] | None = None, system: bool = False) -> None:
    """Write an audit entry in the caller's transaction (other modules pass their session).
    system: done by the platform for nobody in particular (an application), no actor."""
    # Metadata holds ids and keys only, never names or emails (no personal data in audit).
    s.execute(
        text("INSERT INTO identity.audit_log (tenant_id, actor_type, actor_id, action,"
             " object_type, object_id, metadata)"
             " VALUES (:t, :at, :a, :act, :ot, :oid, CAST(:m AS jsonb))"),
        {"t": current.tenant_id, "at": "system" if system else "user",
         "a": None if system else current.user_id, "act": action, "ot": object_type,
         "oid": object_id, "m": json.dumps(metadata or {})},
    )


def audit_entries(s: Session, where: dict[str, Any], before: tuple[Any, int] | None,
                  limit: int) -> list[Any]:
    """Audit rows, newest first, for the audit log screen (the compliance module shapes them).
    where: actor_id, action, object_type, object_id, since, until (each optional)."""
    sql, p = [], dict(where)
    for key, cond in (("actor_id", "actor_id = :actor_id"), ("action", "action = :action"),
                      ("object_type", "object_type = :object_type"),
                      ("object_id", "object_id = :object_id"),
                      ("since", "created_at >= :since"), ("until", "created_at < :until")):
        if where.get(key) is not None:
            sql.append(cond)
    if before:
        sql.append("(created_at, id) < (:b_at, :b_id)")
        p |= {"b_at": before[0], "b_id": before[1]}
    return list(s.execute(text(
        "SELECT id, created_at, actor_type, actor_id, action, object_type, object_id, metadata,"
        " host(ip) AS ip FROM identity.audit_log"
        + (" WHERE " + " AND ".join(sql) if sql else "")
        + " ORDER BY created_at DESC, id DESC LIMIT :n"), p | {"n": limit}).all())


_NAMED = {"role": "identity.roles", "team": "identity.teams",
          "business_unit": "identity.business_units"}


def object_names(s: Session, kind: str, ids: list[UUID]) -> dict[UUID, str]:
    """Names of this module's items (role, team, business unit, user) for the audit log."""
    if kind == "user":
        return names(s, ids)
    if kind not in _NAMED or not ids:
        return {}
    rows = s.execute(text(f"SELECT id, name FROM {_NAMED[kind]} WHERE id = ANY(:ids)"),
                     {"ids": ids}).all()
    return {r.id: r.name for r in rows}


def list_roles(current: CurrentSession) -> list[Role]:
    with tenant_session(_tenant(current)) as s:
        rows = s.execute(text(
            "SELECT r.id, r.name, r.system_key, r.permissions, r.scope,"
            " (SELECT count(*) FROM identity.memberships m WHERE m.role_id = r.id"
            "  AND m.status <> 'deactivated') AS member_count"
            " FROM identity.roles r ORDER BY r.system_key IS NULL, lower(r.name)"))
        return [Role(**r._mapping) for r in rows]


def _role_write(s: Session, sql: str, params: dict[str, Any]) -> Any:
    try:
        with s.begin_nested():
            return s.execute(text(sql), params)
    except IntegrityError as e:  # unique name, or members still hold the role
        raise Conflict("name_taken" if "unique" in str(e.orig).lower() else "in_use") from None


def _role_params(body: RoleIn) -> dict[str, Any]:
    unknown = set(body.permissions) - ALL_PERMISSIONS
    if unknown:
        raise Conflict("unknown_permission")
    return {"n": body.name.strip(), "s": body.scope, "p": sorted(set(body.permissions))}


def _locked(s: Session, current: CurrentSession, role_id: UUID) -> None:
    key = s.execute(text("SELECT system_key FROM identity.roles WHERE id = :id"),
                    {"id": role_id}).first()
    if key is None:
        raise NotFound
    # So no workspace can lose its administrators; the platform admin may still change it.
    if key.system_key == "tenant_admin" and not (current.platform
                                                 or is_platform_admin(current.user_id)):
        raise Conflict("locked")


def create_role(current: CurrentSession, body: RoleIn) -> UUID:
    tenant_id = _tenant(current, "roles.manage")
    role_id = uuid7()
    with tenant_session(tenant_id) as s:
        _role_write(s, "INSERT INTO identity.roles (id, tenant_id, name, permissions, scope)"
                       " VALUES (:id, :t, :n, :p, :s)",
                    {"id": role_id, "t": tenant_id, **_role_params(body)})
        audit(s, current, "role.created", "role", role_id)
    return role_id


def update_role(current: CurrentSession, role_id: UUID, body: RoleIn) -> None:
    with tenant_session(_tenant(current, "roles.manage")) as s:
        _locked(s, current, role_id)
        _role_write(s, "UPDATE identity.roles SET name = :n, permissions = :p, scope = :s"
                       " WHERE id = :id", {"id": role_id, **_role_params(body)})
        audit(s, current, "role.updated", "role", role_id)


def reset_role(current: CurrentSession, role_id: UUID) -> None:
    """Put a built-in role back to its defaults."""
    with tenant_session(_tenant(current, "roles.manage")) as s:
        _locked(s, current, role_id)
        key = s.execute(text("SELECT system_key FROM identity.roles WHERE id = :id"),
                        {"id": role_id}).scalar_one()
        if key is None:
            raise Conflict("not_built_in")
        name, scope, permissions = BUILT_IN_ROLES[key]
        _role_write(s, "UPDATE identity.roles SET name = :n, permissions = :p, scope = :s"
                       " WHERE id = :id",
                    {"id": role_id, "n": name, "s": scope, "p": sorted(set(permissions))})
        audit(s, current, "role.reset", "role", role_id)


def delete_role(current: CurrentSession, role_id: UUID) -> None:
    with tenant_session(_tenant(current, "roles.manage")) as s:
        key = s.execute(text("SELECT system_key FROM identity.roles WHERE id = :id"),
                        {"id": role_id}).first()
        if key is None:
            raise NotFound
        if key.system_key is not None:
            raise Conflict("built_in")  # built-ins can be edited or reset, not removed
        _role_write(s, "DELETE FROM identity.roles WHERE id = :id RETURNING id", {"id": role_id})
        audit(s, current, "role.deleted", "role", role_id)


def list_members(current: CurrentSession) -> list[Member]:
    with tenant_session(_tenant(current)) as s:
        rows = s.execute(text(
            "SELECT m.user_id, u.full_name, u.email, m.role_id, r.name AS role_name, m.status,"
            " m.number, m.place_id, m.timezone, m.bu_id, m.via_platform"
            " FROM identity.memberships m JOIN identity.users u ON u.id = m.user_id"
            " JOIN identity.roles r ON r.tenant_id = m.tenant_id AND r.id = m.role_id"
            " ORDER BY m.status = 'deactivated', lower(u.full_name), u.email")).all()
    places = taxonomy.get_places([r.place_id for r in rows if r.place_id])
    return [Member(**{k: v for k, v in r._mapping.items() if k != "place_id"},
                   place=places.get(r.place_id)) for r in rows]


def update_member(current: CurrentSession, user_id: UUID, change: MemberUpdate) -> None:
    tenant_id = _tenant(current, "users.manage")
    sent = change.model_fields_set
    if user_id == current.user_id and sent & {"role_id", "active"}:
        raise Conflict("self")  # so nobody locks themselves out
    if "place_id" in sent:
        _check_place(change.place_id)
    with tenant_session(tenant_id) as s:
        member = s.execute(text("SELECT u.status, m.bu_id, m.via_platform"
                                " FROM identity.memberships m"
                                " JOIN identity.users u ON u.id = m.user_id"
                                " WHERE m.user_id = :u"), {"u": user_id}).first()
        if member is None:
            raise NotFound
        if member.via_platform:
            raise Conflict("platform_member")  # the platform admin's access isn't the tenant's
        status = member.status
        _check_member_reach(s, current, member.bu_id)
        if "bu_id" in sent:
            _check_member_reach(s, current, change.bu_id)
        if change.full_name is not None:
            # A name belongs to the person's whole account, which may span workspaces:
            # an admin sets it only until they join, then it is theirs to change.
            if status != "invited":
                raise Conflict("has_account")
            s.execute(text("UPDATE identity.users SET full_name = :n WHERE id = :u"),
                      {"n": change.full_name.strip(), "u": user_id})
        if change.bu_id is not None and s.execute(
                text("SELECT 1 FROM identity.business_units WHERE id = :b"),
                {"b": change.bu_id}).first() is None:
            raise NotFound
        for column in ("place_id", "timezone", "bu_id"):
            if column in sent:
                s.execute(text(f"UPDATE identity.memberships SET {column} = :v"
                               " WHERE user_id = :u"),
                          {"v": getattr(change, column), "u": user_id})
        if sent & {"full_name", "place_id", "timezone", "bu_id"}:
            audit(s, current, "member.profile_changed", "user", user_id)
        if change.role_id is not None:
            _check_grant(s, current, change.role_id)
            s.execute(text("UPDATE identity.memberships SET role_id = :r WHERE user_id = :u"),
                      {"r": change.role_id, "u": user_id})
            audit(s, current, "member.role_changed", "user", user_id,
                   {"role_id": str(change.role_id)})
        if change.active is not None:
            # Reactivating someone who never joined puts them back to invited, not active.
            s.execute(
                text("UPDATE identity.memberships SET status = CASE WHEN NOT :on THEN"
                     " 'deactivated' WHEN joined_at IS NULL THEN 'invited' ELSE 'active' END"
                     " WHERE user_id = :u"),
                {"on": change.active, "u": user_id},
            )
            audit(s, current, "member.reactivated" if change.active else "member.deactivated",
                   "user", user_id)


def list_business_units(current: CurrentSession) -> list[BusinessUnit]:
    with tenant_session(_tenant(current)) as s:
        can = _can(s, current, "bu.manage")
        rows = s.execute(text("SELECT id, name, parent_id FROM identity.business_units"
                              " ORDER BY lower(name)"))
        return [BusinessUnit(id=r.id, name=r.name, parent_id=r.parent_id,
                             can_manage=bool(can and can.reaches_bu(r.id))) for r in rows]


def _bu_in_reach(s: Session, current: CurrentSession, bu_id: UUID | None) -> None:
    """bu_id None means a new top-level unit, which needs whole-workspace access."""
    if bu_id is not None and s.execute(text("SELECT 1 FROM identity.business_units"
                                            " WHERE id = :b"), {"b": bu_id}).first() is None:
        raise NotFound
    can = _can(s, current, "bu.manage")
    if can is None or not can.reaches_bu(bu_id):
        raise Forbidden


def _bu_write(s: Session, sql: str, params: dict[str, Any]) -> Any:
    try:
        with s.begin_nested():
            return s.execute(text(sql), params)
    except IntegrityError as e:
        # Unique name per parent; the one-level trigger and parent FK report as their own keys.
        raise Conflict("name_taken" if "unique" in str(e.orig).lower() else "in_use") from None
    except DBAPIError as e:  # the nesting trigger raises a plain error
        if "one level" in str(e).lower():
            raise Conflict("too_deep") from None
        raise


def create_business_unit(current: CurrentSession, body: BusinessUnitIn) -> BusinessUnit:
    tenant_id = _tenant(current, "bu.manage")
    bu_id = uuid7()
    with tenant_session(tenant_id) as s:
        _bu_in_reach(s, current, body.parent_id)
        _bu_write(s, "INSERT INTO identity.business_units (id, tenant_id, name, parent_id)"
                     " VALUES (:id, :t, :n, :p)",
                  {"id": bu_id, "t": tenant_id, "n": body.name.strip(), "p": body.parent_id})
        audit(s, current, "bu.created", "business_unit", bu_id)
    return BusinessUnit(id=bu_id, name=body.name.strip(), parent_id=body.parent_id,
                        can_manage=True)


def rename_business_unit(current: CurrentSession, bu_id: UUID, name: str) -> None:
    with tenant_session(_tenant(current, "bu.manage")) as s:
        _bu_in_reach(s, current, bu_id)
        r = _bu_write(s, "UPDATE identity.business_units SET name = :n WHERE id = :id",
                      {"n": name.strip(), "id": bu_id})
        if r.rowcount == 0:
            raise NotFound
        audit(s, current, "bu.renamed", "business_unit", bu_id)


def delete_business_unit(current: CurrentSession, bu_id: UUID) -> None:
    with tenant_session(_tenant(current, "bu.manage")) as s:
        _bu_in_reach(s, current, bu_id)
        # Refused while sub-units, teams or people point at it (foreign keys): nothing orphaned.
        r = _bu_write(s, "DELETE FROM identity.business_units WHERE id = :id", {"id": bu_id})
        if r.rowcount == 0:
            raise NotFound
        audit(s, current, "bu.deleted", "business_unit", bu_id)


def list_teams(current: CurrentSession) -> list[Team]:
    with tenant_session(_tenant(current)) as s:
        rows = s.execute(text(
            "SELECT t.id, t.name, t.bu_id, t.lead_user_id,"
            " coalesce(array_agg(tm.user_id) FILTER (WHERE tm.user_id IS NOT NULL), '{}')"
            " AS member_ids FROM identity.teams t"
            " LEFT JOIN identity.team_members tm ON tm.team_id = t.id"
            " GROUP BY t.id ORDER BY lower(t.name)"))
        can = _can(s, current, "teams.manage")
        return [Team(**r._mapping, can_manage=bool(can and can.reaches_team(r.id, r.bu_id)))
                for r in rows]


def _team_in_reach(s: Session, current: CurrentSession, team_id: UUID | None,
                   bu_id: UUID | None) -> None:
    """team_id None means a new team. Moving a team checks both its old and new place."""
    can = _can(s, current, "teams.manage")
    if team_id is not None:
        old = s.execute(text("SELECT bu_id FROM identity.teams WHERE id = :id"),
                        {"id": team_id}).first()
        if old is None:
            raise NotFound
        if can is None or not can.reaches_team(team_id, old.bu_id):
            raise Forbidden
    if can is None or not can.reaches_team(team_id, bu_id):
        raise Forbidden


def _save_team(s: Session, tenant_id: UUID, team_id: UUID, body: TeamIn, insert: bool) -> Team:
    members = set(body.member_ids) | ({body.lead_user_id} if body.lead_user_id else set())
    found = s.execute(text("SELECT count(*) FROM identity.memberships"
                           " WHERE user_id = ANY(:ids)"), {"ids": list(members)}).scalar_one()
    if found != len(members):
        raise NotFound  # someone isn't in this workspace
    if body.bu_id and s.execute(text("SELECT 1 FROM identity.business_units WHERE id = :b"),
                                {"b": body.bu_id}).first() is None:
        raise NotFound
    params = {"id": team_id, "t": tenant_id, "n": body.name.strip(), "b": body.bu_id,
              "l": body.lead_user_id}
    try:
        with s.begin_nested():
            if insert:
                s.execute(text("INSERT INTO identity.teams (id, tenant_id, name, bu_id,"
                               " lead_user_id) VALUES (:id, :t, :n, :b, :l)"), params)
            elif s.execute(text("UPDATE identity.teams SET name = :n, bu_id = :b,"
                                " lead_user_id = :l WHERE id = :id RETURNING id"),
                           params).first() is None:
                raise NotFound
    except IntegrityError:
        raise Conflict("name_taken") from None
    s.execute(text("DELETE FROM identity.team_members WHERE team_id = :id"), {"id": team_id})
    for user_id in members:
        s.execute(text("INSERT INTO identity.team_members (tenant_id, team_id, user_id)"
                       " VALUES (:t, :id, :u)"), {"t": tenant_id, "id": team_id, "u": user_id})
    return Team(id=team_id, name=body.name.strip(), bu_id=body.bu_id,
                lead_user_id=body.lead_user_id, member_ids=sorted(members), can_manage=True)


def create_team(current: CurrentSession, body: TeamIn) -> Team:
    tenant_id = _tenant(current, "teams.manage")
    with tenant_session(tenant_id) as s:
        _team_in_reach(s, current, None, body.bu_id)
        team = _save_team(s, tenant_id, uuid7(), body, insert=True)
        audit(s, current, "team.created", "team", team.id)
    return team


def update_team(current: CurrentSession, team_id: UUID, body: TeamIn) -> Team:
    tenant_id = _tenant(current, "teams.manage")
    with tenant_session(tenant_id) as s:
        _team_in_reach(s, current, team_id, body.bu_id)
        team = _save_team(s, tenant_id, team_id, body, insert=False)
        audit(s, current, "team.updated", "team", team_id)
    return team


def delete_team(current: CurrentSession, team_id: UUID) -> None:
    with tenant_session(_tenant(current, "teams.manage")) as s:
        old = s.execute(text("SELECT bu_id FROM identity.teams WHERE id = :id"),
                        {"id": team_id}).first()
        _team_in_reach(s, current, team_id, old.bu_id if old else None)
        if s.execute(text("DELETE FROM identity.teams WHERE id = :id RETURNING id"),
                     {"id": team_id}).first() is None:
            raise NotFound
        audit(s, current, "team.deleted", "team", team_id)


# --- Platform admin (PRD §3.1, §5.1) ------------------------------------------------------
# Tenants come from the request here, unlike everywhere else: each call first checks that the
# signed-in user is in identity.platform_admins (written only by platform tooling).

def is_platform_admin(user_id: UUID) -> bool:
    with Session(engine) as s:
        return s.execute(text("SELECT 1 FROM identity.platform_admins WHERE user_id = :u"),
                         {"u": user_id}).first() is not None


def _platform(current: CurrentSession) -> None:
    if not is_platform_admin(current.user_id):
        raise Forbidden


def platform_tenants(current: CurrentSession) -> list[PlatformTenant]:
    _platform(current)
    with Session(engine) as s:
        rows = s.execute(text("SELECT * FROM identity.platform_tenants(:u)"),
                         {"u": current.user_id}).mappings()
        return [PlatformTenant(**r) for r in rows]


def _platform_audit(tenant_id: UUID, user_id: UUID, action: str,
                    metadata: dict[str, str] | None = None) -> None:
    with tenant_session(tenant_id) as s:
        s.execute(text("INSERT INTO identity.audit_log (tenant_id, actor_type, actor_id, action,"
                       " metadata) VALUES (:t, 'platform_support', :u, :a, CAST(:m AS jsonb))"),
                  {"t": tenant_id, "u": user_id, "a": action, "m": json.dumps(metadata or {})})


def tenant_ids() -> list[UUID]:
    """Every active workspace, for nightly jobs (workers only; no tenant is set)."""
    with Session(engine) as s:
        return list(s.execute(text("SELECT identity.tenant_ids()")).scalars())


def shares_bank(s: Session) -> bool:
    """The current workspace shares with the common bank (the platform admin's switch)."""
    return bool(s.execute(text("SELECT shared_bank_access FROM identity.tenants"
                               " WHERE id = core.current_tenant_id()")).scalar())


def set_shared_bank(current: CurrentSession, tenant_id: UUID, on: bool) -> None:
    _platform(current)
    with Session(engine) as s, s.begin():
        found = s.execute(text("SELECT identity.platform_set_shared_bank(:u, :t, :on)"),
                          {"u": current.user_id, "t": tenant_id, "on": on}).scalar()
    if not found:
        raise NotFound
    _platform_audit(tenant_id, current.user_id, "platform.shared_bank_changed",
                    {"on": str(on).lower()})


def open_tenant(current: CurrentSession, tenant_id: UUID, ip: str | None,
                user_agent: str | None) -> str:
    """Enter a tenant as platform admin: a Tenant admin membership marked via_platform (made
    or restored here), then a new session in it. Returns the session token."""
    if tenant_id not in {t.id for t in platform_tenants(current)}:  # also checks the admin
        raise NotFound
    with tenant_session(tenant_id) as s:
        admin = s.execute(text("SELECT id FROM identity.roles WHERE system_key = 'tenant_admin'")
                          ).scalar_one()
        member = s.execute(text("SELECT via_platform FROM identity.memberships"
                                " WHERE user_id = :u"), {"u": current.user_id}).first()
        if member is None:
            s.execute(text("INSERT INTO identity.memberships (id, tenant_id, user_id, role_id,"
                           " status, joined_at, number, via_platform)"
                           " VALUES (:id, :t, :u, :r, 'active', now(), :n, true)"),
                      {"id": uuid7(), "t": tenant_id, "u": current.user_id, "r": admin,
                       "n": _next_number(s, tenant_id)})
        elif member.via_platform:  # the tenant can't lock the platform admin out
            s.execute(text("UPDATE identity.memberships SET role_id = :r, status = 'active'"
                           " WHERE user_id = :u"), {"r": admin, "u": current.user_id})
    _platform_audit(tenant_id, current.user_id, "platform.opened")
    logout(current)
    return _start_session(current.user_id, ip, user_agent, tenant_id=tenant_id)


def audit_platform_request(current: CurrentSession, method: str, path: str) -> None:
    """Every request a platform admin makes inside a tenant lands in its audit log. The path
    holds only ids (never query strings, which can carry search text)."""
    if current.platform and current.tenant_id:
        _platform_audit(current.tenant_id, current.user_id, "platform.request",
                        {"method": method, "path": path[:300]})
