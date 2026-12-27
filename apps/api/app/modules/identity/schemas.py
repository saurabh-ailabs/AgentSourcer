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
