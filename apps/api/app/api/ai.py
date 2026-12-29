from fastapi import APIRouter

from app.api.deps import Current
from app.modules.llm import service as llm
from app.modules.llm.schemas import KeyIn, KeyStatus

router = APIRouter(tags=["ai"])


@router.get("/settings/ai")
def status(current: Current) -> KeyStatus:
    return llm.key_status(current)


@router.put("/settings/ai/key")
def set_key(body: KeyIn, current: Current) -> KeyStatus:
    return llm.set_key(current, body.api_key)


@router.delete("/settings/ai/key")
def remove_key(current: Current) -> KeyStatus:
    return llm.remove_key(current)
