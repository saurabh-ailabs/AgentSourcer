"""Talent bank saved searches (with in-app alert counts) and talent pools. Synthetic data only."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from uuid_utils.compat import uuid7

from app.api.test_auth import browser
from app.api.test_bank import EVERYTHING, RAVI, names, people
from app.api.test_candidates import add
from app.api.test_jobs import setup
from app.api.test_jobs import taxonomy as taxonomy  # noqa: F401 (fixture)
from app.api.test_org import add_member, sign_in
from app.api.test_org import places as places  # noqa: F401 (fixture)
from app.api.test_processes import set_role
from app.core.tenant import tenant_session

NEHA = {"full_name": "Neha Iyer", "current_title": "Data Scientist", "current_company": "Hooli"}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def team(tenant: UUID, *members: UUID) -> UUID:
    team_id = uuid7()
    with tenant_session(tenant) as s:
        s.execute(text("INSERT INTO identity.teams (id, tenant_id, name) VALUES (:id, :t, :n)"),
                  {"id": team_id, "t": tenant, "n": f"Team {team_id}"})
        for u in members:
            s.execute(text("INSERT INTO identity.team_members (tenant_id, team_id, user_id)"
                           " VALUES (:t, :id, :u)"), {"t": tenant, "id": team_id, "u": u})
    return team_id


def searches(client: TestClient) -> dict[str, dict[str, Any]]:
    r = client.get("/bank/saved-searches")
    assert r.status_code == 200, r.text
    return {x["name"]: x for x in r.json()}


def test_saved_search_alerts_and_sharing(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    j, _ = people(client, ws)
    other = add_member(ws["tenant"])
    set_role(ws["tenant"], other, "tenant", ["candidates.view"])
    shared = team(ws["tenant"], ws["user"], other)
    lonely = team(ws["tenant"], other)

    r = client.post("/bank/saved-searches", json={"name": "  Data  people ", "alert_enabled": True,
                                                  "filter": {"q": "data"},
                                                  "shared_team_id": str(shared)})
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved["name"] == "Data people" and saved["mine"] and saved["new_count"] == 0
    assert client.post("/bank/saved-searches", json={
        "name": "x", "filter": {}, "shared_team_id": str(lonely)}).status_code == 404

    add(client, j, candidate=NEHA)  # a new match
    add(client, j, candidate={**RAVI, "email": "ravi2@example.com"})  # not a match
    assert searches(client)["Data people"]["new_count"] == 1
    assert client.get("/bank/alerts").json() == {"new": 1}
    assert client.post(f"/bank/saved-searches/{saved['id']}/seen").status_code == 204
    assert client.get("/bank/alerts").json() == {"new": 0}

    sid = saved["id"]
    assert client.patch(f"/bank/saved-searches/{sid}",
                        json={"name": "Data folk", "alert_enabled": False}).status_code == 204
    s = searches(client)["Data folk"]
    assert s["new_count"] is None and s["filter"]["q"] == "data"

    sign_in(client, other)  # the team sees it, read-only, with no alert of their own
    theirs = searches(client)["Data folk"]
    assert not theirs["mine"] and theirs["new_count"] is None
    assert client.patch(f"/bank/saved-searches/{sid}", json={"name": "Mine"}).status_code == 404
    assert client.delete(f"/bank/saved-searches/{sid}").status_code == 404

    sign_in(client, ws["user"])
    assert client.patch(f"/bank/saved-searches/{sid}",
                        json={"shared_team_id": None}).status_code == 204
    sign_in(client, other)
    assert searches(client) == {}
    sign_in(client, ws["user"])
    assert client.delete(f"/bank/saved-searches/{sid}").status_code == 204
    assert searches(client) == {}


def test_pools(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    _, ids = people(client, ws)
    r = client.post("/bank/pools", json={"name": "Silver medalists"})
    assert r.status_code == 201, r.text
    pool = r.json()["id"]
    assert client.post("/bank/pools", json={"name": "silver  MEDALISTS"}).status_code == 409
    other = client.post("/bank/pools", json={"name": "Campus"}).json()["id"]
    assert client.patch(f"/bank/pools/{other}",
                        json={"name": "Silver medalists"}).status_code == 409

    out = client.post(f"/bank/pools/{pool}/members", json={"filter": {"q": "data"}}).json()
    assert len(out["candidate_ids"]) == 2 and out["already"] == 0
    again = client.post(f"/bank/pools/{pool}/members", json={"ids": [ids["Asha Rao"]]}).json()
    assert again == {"candidate_ids": [], "already": 1}
    assert names(client, pool_ids=[pool]) == ["=Meena Shah", "Asha Rao"]
    counts = {p["name"]: p["count"] for p in client.get("/bank/options").json()["pools"]}
    assert counts == {"Campus": 0, "Silver medalists": 2}

    gone = client.post(f"/bank/pools/{pool}/members/remove",
                       json={"ids": [ids["Asha Rao"]]}).json()
    assert gone["candidate_ids"] == [ids["Asha Rao"]]
    assert names(client, pool_ids=[pool]) == ["=Meena Shah"]
    client.post(f"/bank/pools/{pool}/members", json={"ids": gone["candidate_ids"]})  # undo
    assert names(client, pool_ids=[pool]) == ["=Meena Shah", "Asha Rao"]

    deleted = client.delete(f"/bank/pools/{pool}")
    assert sorted(deleted.json()["candidate_ids"]) == sorted([ids["Asha Rao"], ids["=Meena Shah"]])
    assert client.delete(f"/bank/pools/{pool}").status_code == 404
    assert len(names(client)) == 3  # candidates stay

    set_role(ws["tenant"], ws["user"], "tenant", ["candidates.view"])
    assert client.post("/bank/pools", json={"name": "Nope"}).status_code == 403
    assert client.post(f"/bank/pools/{other}/members",
                       json={"ids": [ids["Asha Rao"]]}).status_code == 403


def test_other_tenants_lists_are_out_of_reach(client: TestClient) -> None:
    ws = setup(client, EVERYTHING)
    _, ids = people(client, ws)
    pool = client.post("/bank/pools", json={"name": "Ours"}).json()["id"]
    client.post(f"/bank/pools/{pool}/members", json={"ids": list(ids.values())})
    sid = client.post("/bank/saved-searches", json={"name": "Ours", "filter": {}}).json()["id"]

    setup(client, EVERYTHING)  # another tenant
    assert searches(client) == {}
    assert client.get("/bank/options").json()["pools"] == []
    assert client.patch(f"/bank/saved-searches/{sid}", json={"name": "x"}).status_code == 404
    assert client.delete(f"/bank/saved-searches/{sid}").status_code == 404
    assert client.patch(f"/bank/pools/{pool}", json={"name": "x"}).status_code == 404
    assert client.delete(f"/bank/pools/{pool}").status_code == 404
    assert client.post(f"/bank/pools/{pool}/members",
                       json={"ids": list(ids.values())}).status_code == 404
    removed = client.post(f"/bank/pools/{pool}/members/remove", json={"ids": list(ids.values())})
    assert removed.json()["candidate_ids"] == []
    mine = client.post("/bank/pools", json={"name": "Mine"}).json()["id"]
    assert client.post(f"/bank/pools/{mine}/members",
                       json={"ids": list(ids.values())}).json()["candidate_ids"] == []

    sign_in(client, ws["user"])
    assert names(client, pool_ids=[pool]) == ["=Meena Shah", "Asha Rao", "Ravi Kumar"]
