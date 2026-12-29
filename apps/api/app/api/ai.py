from fastapi import APIRouter, Response

from app.api.deps import Current
from app.modules.llm import service as llm
from app.modules.llm.schemas import KeyIn, KeyOut, KeyStatus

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


@router.post("/settings/ai/key/reveal")
def reveal_key(current: Current, response: Response) -> KeyOut:
    response.headers["Cache-Control"] = "no-store"
    return KeyOut(api_key=llm.reveal_key(current))
