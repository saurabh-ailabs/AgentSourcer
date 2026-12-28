from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import Current
from app.modules.identity import service as identity
from app.modules.identity.schemas import (
    BusinessUnit,
    BusinessUnitIn,
    Member,
    MemberUpdate,
    ProfileUpdate,
    Role,
    RoleIn,
    Team,
    TeamIn,
)
from app.modules.taxonomy import service as taxonomy
from app.modules.taxonomy.schemas import Place

# Forbidden → 403, NotFound → 404, Conflict → 409: mapped once in main.py.
router = APIRouter(tags=["organisation"])


@router.get("/roles")
def roles(current: Current) -> list[Role]:
    return identity.list_roles(current)


@router.post("/roles", status_code=201)
def create_role(body: RoleIn, current: Current) -> UUID:
    return identity.create_role(current, body)


@router.put("/roles/{role_id}", status_code=204)
def update_role(role_id: UUID, body: RoleIn, current: Current) -> None:
    identity.update_role(current, role_id, body)


@router.post("/roles/{role_id}/reset", status_code=204)
def reset_role(role_id: UUID, current: Current) -> None:
    identity.reset_role(current, role_id)


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(role_id: UUID, current: Current) -> None:
    identity.delete_role(current, role_id)


@router.patch("/me/profile", status_code=204)
def update_profile(body: ProfileUpdate, current: Current) -> None:
    identity.update_profile(current, body)


@router.get("/places")
def places(q: Annotated[str, Query(max_length=100)], current: Current) -> list[Place]:
    return taxonomy.search_places(q)


@router.get("/members")
def members(current: Current) -> list[Member]:
    return identity.list_members(current)


@router.patch("/members/{user_id}", status_code=204)
def update_member(user_id: UUID, body: MemberUpdate, current: Current) -> None:
    identity.update_member(current, user_id, body)


@router.get("/business-units")
def business_units(current: Current) -> list[BusinessUnit]:
    return identity.list_business_units(current)


@router.post("/business-units", status_code=201)
def create_business_unit(body: BusinessUnitIn, current: Current) -> BusinessUnit:
    return identity.create_business_unit(current, body)


@router.patch("/business-units/{bu_id}", status_code=204)
def rename_business_unit(bu_id: UUID, body: BusinessUnitIn, current: Current) -> None:
    identity.rename_business_unit(current, bu_id, body.name)


@router.delete("/business-units/{bu_id}", status_code=204)
def delete_business_unit(bu_id: UUID, current: Current) -> None:
    identity.delete_business_unit(current, bu_id)


@router.get("/teams")
def teams(current: Current) -> list[Team]:
    return identity.list_teams(current)


@router.post("/teams", status_code=201)
def create_team(body: TeamIn, current: Current) -> Team:
    return identity.create_team(current, body)


@router.put("/teams/{team_id}")
def update_team(team_id: UUID, body: TeamIn, current: Current) -> Team:
    return identity.update_team(current, team_id, body)


@router.delete("/teams/{team_id}", status_code=204)
def delete_team(team_id: UUID, current: Current) -> None:
    identity.delete_team(current, team_id)
