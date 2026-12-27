from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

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


class Workspace(BaseModel):
    id: UUID
    name: str
    slug: str
    theme_key: str | None


class User(BaseModel):
    id: UUID
    email: str
    full_name: str


class Me(BaseModel):
    user: User
    workspace: Workspace | None
    permissions: list[str]
    workspaces: list[Workspace]


# --- Organisation (PRD §5.3–5.5) ---------------------------------------------------------

class Role(BaseModel):
    id: UUID
    name: str
    system_key: str | None


class Member(BaseModel):
    user_id: UUID
    full_name: str
    email: str
    role_id: UUID
    role_name: str
    status: Literal["invited", "active", "deactivated"]


class MemberUpdate(BaseModel):
    role_id: UUID | None = None
    active: bool | None = None


class BusinessUnit(BaseModel):
    id: UUID
    name: str
    parent_id: UUID | None


class BusinessUnitIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: UUID | None = None


class Team(BaseModel):
    id: UUID
    name: str
    bu_id: UUID | None
    lead_user_id: UUID | None
    member_ids: list[UUID]


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    bu_id: UUID | None = None
    lead_user_id: UUID | None = None
    member_ids: list[UUID] = Field(default_factory=list, max_length=500)
