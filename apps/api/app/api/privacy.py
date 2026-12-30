from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Current
from app.modules.compliance import service as compliance
from app.modules.compliance.schemas import BlockIn, CandidateExport, Privacy

router = APIRouter(tags=["privacy"])


@router.get("/settings/privacy")
def privacy(current: Current) -> Privacy:
    """The block list and the log of delete and export requests."""
    return compliance.privacy(current)


@router.post("/settings/privacy/blocks", status_code=204)
def add_block(body: BlockIn, current: Current) -> None:
    compliance.add_block(current, body)


@router.delete("/settings/privacy/blocks/{block_id}", status_code=204)
def remove_block(block_id: UUID, current: Current) -> None:
    compliance.remove_block(current, block_id)


@router.get("/candidates/{candidate_id}/export")
def export_candidate(candidate_id: UUID, current: Current) -> CandidateExport:
    """Everything held on this person, for a subject access request."""
    return compliance.export_candidate(current, candidate_id)


@router.delete("/candidates/{candidate_id}", status_code=204)
def delete_candidate(candidate_id: UUID, current: Current) -> None:
    """Permanent, and blocks them from being added again (a deletion request)."""
    compliance.delete_candidate(current, candidate_id)
