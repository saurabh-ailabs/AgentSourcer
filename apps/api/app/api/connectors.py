from fastapi import APIRouter

from app.api.deps import Current
from app.modules.connectors import service as connectors
from app.modules.connectors.schemas import KeyedSource, SourcesStatus, TokenIn

router = APIRouter(tags=["connectors"])


@router.get("/settings/sources")
def status(current: Current) -> SourcesStatus:
    """External sources for sourcing: which keys the workspace added (GitHub, X-ray)."""
    return connectors.status(current)


@router.put("/settings/sources/{key}")
def set_token(key: KeyedSource, body: TokenIn, current: Current) -> SourcesStatus:
    """Checked with the provider before it's saved (encrypted). 409 invalid_token if refused."""
    return connectors.set_token(current, key, body)


@router.delete("/settings/sources/{key}")
def remove_token(key: KeyedSource, current: Current) -> SourcesStatus:
    """GitHub goes back to its free limits; X-ray stops running."""
    return connectors.remove_token(current, key)
