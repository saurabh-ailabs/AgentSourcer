from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.modules.taxonomy.schemas import Place

_TIMEZONES = available_timezones()


def _known_timezone(tz: str | None) -> str | None:
    if tz is not None and tz not in _TIMEZONES:
        raise ValueError("unknown timezone")
    return tz


Timezone = Annotated[str | None, AfterValidator(_known_timezone)]
Scope = Literal["tenant", "bu", "team", "own_assigned"]

PASSWORD = Field(min_length=10, max_length=128)


class PasswordLogin(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class EmailOnly(BaseModel):
    email: EmailStr


class TokenOnly(BaseModel):
    token: str = Field(max_length=200)


class LinkToken(BaseModel):
    token: str = Field(max_length=200)
    purpose: Literal["magic_link", "password_reset"]


class LinkEmail(BaseModel):
    email: str


class InviteDetails(BaseModel):
    workspace_name: str
    email: str
    has_account: bool  # True: accept with one click; False: set a name and password first
    full_name: str  # what the admin entered when inviting, to prefill; may be empty


class AcceptInvite(BaseModel):
    token: str = Field(max_length=200)
    # Required for a new account only; someone who already has one keeps their name and password.
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    password: str | None = Field(default=None, min_length=10, max_length=128)


class ResetPassword(BaseModel):
    token: str = Field(max_length=200)
    password: str = PASSWORD


class SwitchWorkspace(BaseModel):
    tenant_id: UUID


class Invite(BaseModel):
    email: EmailStr
    role_id: UUID
    full_name: str | None = Field(default=None, max_length=200)  # used for a new account only
    place_id: int | None = None
    timezone: Timezone = None
    bu_id: UUID | None = None


class Workspace(BaseModel):
    id: UUID
    name: str
    slug: str
    theme_key: str | None
    via_platform: bool = False  # entered as platform admin, not a member


class User(BaseModel):
    id: UUID
    email: str
    full_name: str


class Profile(BaseModel):
    """Who someone is in the current workspace: number, location, working timezone."""
    number: int
    place: Place | None
    timezone: str | None
    scope: Scope  # their role's data access
    reach_bu_ids: list[UUID]  # business units in reach when scope is bu or team


class ProfileUpdate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    place_id: int | None = None
    timezone: Timezone = None


class Me(BaseModel):
    user: User
    workspace: Workspace | None
    profile: Profile | None
    permissions: list[str]
    workspaces: list[Workspace]
    platform_admin: bool = False  # may open the Platform area
    platform_access: bool = False  # this session is inside a tenant as platform admin


# --- Organisation (PRD §5.3–5.5) ---------------------------------------------------------

class Role(BaseModel):
    id: UUID
    name: str
    system_key: str | None
    permissions: list[str]
    scope: Scope
    member_count: int


class RoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scope: Scope
    permissions: list[str] = Field(max_length=50)


class Member(BaseModel):
    user_id: UUID
    full_name: str
    email: str
    role_id: UUID
    role_name: str
    status: Literal["invited", "active", "deactivated"]
    number: int
    place: Place | None
    timezone: str | None
    bu_id: UUID | None
    via_platform: bool = False  # the platform admin, in to support this workspace


class MemberUpdate(BaseModel):
    """Only the fields sent change; send place_id or timezone as null to clear it."""
    role_id: UUID | None = None
    active: bool | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=200)  # until they join
    place_id: int | None = None
    timezone: Timezone = None
    bu_id: UUID | None = None  # their business unit, for "their business unit" data access


class BusinessUnit(BaseModel):
    id: UUID
    name: str
    parent_id: UUID | None
    can_manage: bool  # the viewer may rename or delete it, or add sub-units


class BusinessUnitIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: UUID | None = None


class Team(BaseModel):
    id: UUID
    name: str
    bu_id: UUID | None
    lead_user_id: UUID | None
    member_ids: list[UUID]
    can_manage: bool  # the viewer may edit or delete it


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    bu_id: UUID | None = None
    lead_user_id: UUID | None = None
    member_ids: list[UUID] = Field(default_factory=list, max_length=500)


class AuditEntry(BaseModel):
    """One audit log row about an object, with the actor's display name for history screens."""
    at: datetime
    actor_name: str
    action: str
    metadata: dict[str, str]


# --- Platform admin (PRD §3.1, §5.1) ------------------------------------------------------

class PlatformTenant(BaseModel):
    id: UUID
    name: str
    slug: str
    status: str
    shared_bank_access: bool
    members: int
    created_at: datetime


class SharedBankAccess(BaseModel):
    shared_bank_access: bool
