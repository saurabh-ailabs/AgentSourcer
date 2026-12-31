from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.bank.schemas import Candidate
from app.modules.careers.schemas import ApplicationRecord
from app.modules.comms.schemas import Interview, Message, PortalInvite
from app.modules.workspace.schemas import CandidateEntry, Note

BlockKind = Literal["email", "phone", "url"]


class BlockIn(BaseModel):
    kind: BlockKind
    value: str = Field(min_length=3, max_length=500)


class Block(BaseModel):
    """A blocked person. Only a keyed hash is kept, so the value itself can't be shown."""
    id: UUID
    kind: BlockKind
    reason: Literal["deleted", "requested"]
    created_at: datetime
    created_by_name: str | None
    platform: bool  # added by the platform admin for every workspace


class DataRequest(BaseModel):
    id: UUID
    type: Literal["access", "export", "delete"]
    status: str
    received_at: datetime
    completed_at: datetime | None
    handled_by_name: str | None


class Privacy(BaseModel):
    blocks: list[Block]
    requests: list[DataRequest]


class CandidateExport(BaseModel):
    """Everything the workspace holds on one person (a subject access request)."""
    exported_at: datetime
    candidate: Candidate
    jobs: list[CandidateEntry]
    notes: list[Note]
    applications: list[ApplicationRecord]
    emails: list[Message]
    interviews: list[Interview]
    portal_invites: list[PortalInvite]


ActorType = Literal["user", "system", "platform_support", "api_key"]


class AuditEntry(BaseModel):
    """One audit log line. Names are looked up when shown; the log itself holds ids only."""
    id: int
    created_at: datetime
    actor_type: ActorType
    actor_id: UUID | None
    actor_name: str | None
    action: str
    object_type: str | None
    object_id: UUID | None
    object_name: str | None  # None: a kind we don't name, or the item was deleted
    metadata: dict[str, str]
    ip: str | None


class AuditPage(BaseModel):
    items: list[AuditEntry]
    next_cursor: str | None  # pass back as `cursor` for older entries


class AuditFilter(BaseModel):
    actor_id: UUID | None = None
    action: str | None = Field(default=None, max_length=64)
    object_type: str | None = Field(default=None, max_length=32)
    object_id: UUID | None = None
    since: datetime | None = None
    until: datetime | None = None
