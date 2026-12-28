"""Organisation: members, business units, teams. Synthetic data only."""

from collections.abc import Iterator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from uuid_utils.compat import uuid7

from app.api.test_auth import PASSWORD, _hash, browser, email_of, make_workspace
from app.core.tenant import tenant_session

ADMIN = ("users.manage", "bu.manage", "teams.manage")


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def add_member(tenant: UUID) -> UUID:
    """Another active member of `tenant`, with no permissions."""
    user, role = uuid7(), uuid7()
    with tenant_session(tenant) as s:
        s.execute(text("INSERT INTO identity.roles (id, tenant_id, name, permissions, scope)"
                       " VALUES (:r, :t, :n, '{}', 'own_assigned')"),
                  {"r": role, "t": tenant, "n": f"Member {role}"})
        s.execute(text("INSERT INTO identity.users (id, email, full_name, password_hash, status)"
                       " VALUES (:u, :e, 'Second User', :h, 'active')"),
                  {"u": user, "e": email_of(user), "h": _hash})
        s.execute(text("INSERT INTO identity.memberships (id, tenant_id, user_id, role_id, status,"
                       " joined_at) VALUES (:id, :t, :u, :r, 'active', now())"),
                  {"id": uuid7(), "t": tenant, "u": user, "r": role})
    return user


def sign_in(client: TestClient, user: UUID) -> None:
    r = client.post("/auth/login", json={"email": email_of(user), "password": PASSWORD})
    assert r.status_code == 204


def test_members_list_role_change_and_deactivation(client: TestClient) -> None:
    ws = make_workspace(permissions=ADMIN)
    other = add_member(ws["tenant"])
    sign_in(client, ws["user"])
    assert {m["user_id"] for m in client.get("/members").json()} == {str(ws["user"]), str(other)}
    assert client.patch(f"/members/{other}", json={"role_id": str(ws["role"])}).status_code == 204
    assert client.patch(f"/members/{other}", json={"active": False}).status_code == 204
    statuses = {m["user_id"]: m["status"] for m in client.get("/members").json()}
    assert statuses[str(other)] == "deactivated"
    # Nobody can change their own access (no lock-outs).
    assert client.patch(f"/members/{ws['user']}", json={"active": False}).status_code == 409
    with tenant_session(ws["tenant"]) as s:
        actions = s.execute(text("SELECT action FROM identity.audit_log"
                                 " WHERE object_id = :u ORDER BY id"), {"u": other}).scalars()
        assert list(actions) == ["member.role_changed", "member.deactivated"]


def test_changes_need_permission(client: TestClient) -> None:
    ws = make_workspace()
    sign_in(client, ws["user"])
    assert client.get("/members").status_code == 200  # everyone can list
    assert client.post("/business-units", json={"name": "Sales"}).status_code == 403
    assert client.post("/teams", json={"name": "Platform"}).status_code == 403


def test_business_units_nest_one_level(client: TestClient) -> None:
    ws = make_workspace(permissions=ADMIN)
    sign_in(client, ws["user"])
    eng = client.post("/business-units", json={"name": "Engineering"}).json()
    web = client.post("/business-units", json={"name": "Web", "parent_id": eng["id"]}).json()
    too_deep = client.post("/business-units", json={"name": "Css", "parent_id": web["id"]})
    assert too_deep.status_code == 409 and too_deep.json()["detail"] == "too_deep"
    dup = client.post("/business-units", json={"name": "Engineering"})
    assert dup.json()["detail"] == "name_taken"
    in_use = client.delete(f"/business-units/{eng['id']}")  # still has a sub-unit
    assert in_use.status_code == 409 and in_use.json()["detail"] == "in_use"
    renamed = client.patch(f"/business-units/{web['id']}", json={"name": "Frontend"})
    assert renamed.status_code == 204
    assert client.delete(f"/business-units/{web['id']}").status_code == 204
    assert [b["name"] for b in client.get("/business-units").json()] == ["Engineering"]


def test_team_with_lead_and_members(client: TestClient) -> None:
    ws = make_workspace(permissions=ADMIN)
    other = add_member(ws["tenant"])
    sign_in(client, ws["user"])
    team = client.post("/teams", json={"name": "Platform", "lead_user_id": str(other)}).json()
    assert team["member_ids"] == [str(other)]  # the lead is always a member
    r = client.put(f"/teams/{team['id']}", json={"name": "Platform", "lead_user_id": str(other),
                                                 "member_ids": [str(ws["user"])]})
    assert set(r.json()["member_ids"]) == {str(ws["user"]), str(other)}
    assert client.get("/teams").json()[0]["name"] == "Platform"
    assert client.delete(f"/teams/{team['id']}").status_code == 204


def test_other_tenants_organisation_is_not_found(client: TestClient) -> None:
    a = make_workspace(permissions=ADMIN)
    b = make_workspace(permissions=ADMIN)
    b_member = add_member(b["tenant"])
    sign_in(client, b["user"])
    b_bu = client.post("/business-units", json={"name": "B only"}).json()
    b_team = client.post("/teams", json={"name": "B team"}).json()
    client.post("/auth/logout")
    sign_in(client, a["user"])
    assert client.patch(f"/members/{b_member}", json={"active": False}).status_code == 404
    assert client.patch(f"/business-units/{b_bu['id']}", json={"name": "x"}).status_code == 404
    assert client.delete(f"/business-units/{b_bu['id']}").status_code == 404
    under_b = client.post("/business-units", json={"name": "x", "parent_id": b_bu["id"]})
    assert under_b.status_code == 404
    assert client.put(f"/teams/{b_team['id']}", json={"name": "x"}).status_code == 404
    assert client.delete(f"/teams/{b_team['id']}").status_code == 404
    # Can't add another tenant's user or BU to my team either.
    with_b_member = client.post("/teams", json={"name": "Mine", "member_ids": [str(b_member)]})
    assert with_b_member.status_code == 404
    assert client.post("/teams", json={"name": "Mine", "bu_id": b_bu["id"]}).status_code == 404
    assert client.get("/business-units").json() == [] and client.get("/teams").json() == []
