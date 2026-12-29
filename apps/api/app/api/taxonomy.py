from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import Current
from app.modules.taxonomy import service as taxonomy
from app.modules.taxonomy.schemas import Skill, Title

# Global reference data: any signed-in user can search it; nothing here is tenant data.
router = APIRouter(tags=["taxonomy"])


@router.get("/skills")
def skills(q: Annotated[str, Query(max_length=100)], current: Current) -> list[Skill]:
    return taxonomy.search_skills(q)


@router.get("/titles")
def titles(q: Annotated[str, Query(max_length=100)], current: Current) -> list[Title]:
    return taxonomy.search_titles(q)
