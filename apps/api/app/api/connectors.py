from fastapi import APIRouter

from app.api.deps import Current
from app.modules.connectors import service as connectors
from app.modules.connectors.schemas import (
    BoardAccountIn,
    BoardKey,
    KeyedSource,
    SourcesStatus,
    TokenIn,
)

router = APIRouter(tags=["connectors"])


@router.get("/settings/sources")
def status(current: Current) -> SourcesStatus:
    """External sources for sourcing: which keys and job board accounts the workspace added."""
    return connectors.status(current)


@router.put("/settings/sources/{key}")
def set_token(key: KeyedSource, body: TokenIn, current: Current) -> SourcesStatus:
    """Checked with the provider before it's saved (encrypted). 409 invalid_token if refused."""
    return connectors.set_token(current, key, body)


@router.put("/settings/sources/accounts/{key}")
def set_account(key: BoardKey, body: BoardAccountIn, current: Current) -> SourcesStatus:
    """A job board account, stored encrypted. Not checked yet: searching boards isn't built."""
    return connectors.set_account(current, key, body)


@router.delete("/settings/sources/{key}")
def remove_token(key: KeyedSource | BoardKey, current: Current) -> SourcesStatus:
    """GitHub goes back to its free limits; X-ray stops running; a board account is deleted."""
    return connectors.remove_token(current, key)
