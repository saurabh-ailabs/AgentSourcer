from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Current
from app.modules.identity import service as identity
from app.modules.identity.schemas import (
    BusinessUnit,
    BusinessUnitIn,
    Member,
    MemberUpdate,
    Role,
    Team,
    TeamIn,
)

# Forbidden → 403, NotFound → 404, Conflict → 409: mapped once in main.py.
router = APIRouter(tags=["organisation"])


@router.get("/roles")
def roles(current: Current) -> list[Role]:
    return identity.list_roles(current)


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
