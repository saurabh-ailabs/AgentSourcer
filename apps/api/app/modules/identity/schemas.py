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


class InviteDetails(BaseModel):
    workspace_name: str
    email: str


class AcceptInvite(BaseModel):
    token: str = Field(max_length=200)
    full_name: str = Field(min_length=1, max_length=200)
    password: str = PASSWORD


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
