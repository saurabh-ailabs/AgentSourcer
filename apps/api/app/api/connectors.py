from fastapi import APIRouter

from app.api.deps import Current
from app.modules.connectors import service as connectors
from app.modules.connectors.schemas import SourcesStatus, TokenIn

router = APIRouter(tags=["connectors"])


@router.get("/settings/sources")
def status(current: Current) -> SourcesStatus:
    """External sources for sourcing: whether the workspace added its own GitHub token."""
    return connectors.status(current)


@router.put("/settings/sources/github")
def set_github_token(body: TokenIn, current: Current) -> SourcesStatus:
    """Checked with GitHub before it's saved (encrypted). 409 invalid_token if GitHub refuses."""
    return connectors.set_github_token(current, body)


@router.delete("/settings/sources/github")
def remove_github_token(current: Current) -> SourcesStatus:
    """Back to GitHub's free limits."""
    return connectors.remove_github_token(current)
