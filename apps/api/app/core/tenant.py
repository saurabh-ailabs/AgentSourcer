from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import engine


@contextmanager
def tenant_session(tenant_id: UUID) -> Iterator[Session]:
    """One transaction scoped to a tenant: RLS sees only this tenant's rows.

    The tenant must come from the session (API) or the task payload (workers), never from
    request input (CLAUDE.md).
    """
    with Session(engine) as session, session.begin():
        # set_config(..., true) is SET LOCAL: it ends with the transaction, so a pooled
        # connection never carries one tenant into the next request.
        session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)}
        )
        yield session
