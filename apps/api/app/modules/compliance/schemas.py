from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.bank.schemas import Candidate
from app.modules.careers.schemas import ApplicationRecord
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
