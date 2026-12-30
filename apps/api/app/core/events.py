"""Domain events through the outbox (ARCHITECTURE §4.2): written in the caller's transaction,
so an event exists only if the change it reports was saved; a worker hands them on later.

Payloads hold ids and codes only, never names or contact details (CLAUDE.md).
"""

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import engine


def emit(s: Session, type_: str, **payload: Any) -> None:
    """Record an event for the session's tenant (set by tenant_session)."""
    s.execute(text("INSERT INTO core.outbox_events (tenant_id, type, payload)"
                   " VALUES (core.current_tenant_id(), :t, CAST(:p AS jsonb))"),
              {"t": type_, "p": json.dumps(payload, default=str)})


@dataclass
class Event:
    id: int
    tenant_id: UUID
    type: str
    payload: dict[str, Any]


def claim(n: int = 100) -> list[Event]:
    """Take up to n waiting events, oldest first (workers only; any tenant)."""
    with Session(engine) as s, s.begin():
        rows = s.execute(text("SELECT * FROM core.claim_events(:n)"), {"n": n}).all()
    return [Event(r.id, r.tenant_id, r.type, r.payload) for r in rows]


def release(event_id: int) -> None:
    """Put back an event whose handling failed, to try again (up to 5 tries)."""
    with Session(engine) as s, s.begin():
        s.execute(text("SELECT core.release_event(:id)"), {"id": event_id})


def prune() -> None:
    """Remove events handled more than 7 days ago (nightly)."""
    with Session(engine) as s, s.begin():
        s.execute(text("SELECT core.prune_events()"))
