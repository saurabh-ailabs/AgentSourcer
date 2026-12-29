"""Organisation: members, business units, teams. Synthetic data only."""

from collections.abc import Iterator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from uuid_utils.compat import uuid7

from app.api.test_auth import (
    PASSWORD,
    _hash,
    browser,
    email_of,
    make_workspace,
    outbox,  # noqa: F401, F811 (fixture)
    token_from,
)
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.identity.service import BUILT_IN_ROLES

ADMIN = ("users.manage", "bu.manage", "teams.manage", "roles.manage")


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
                       " joined_at, number) VALUES (:id, :t, :u, :r, 'active', now(),"
                       " (SELECT max(number) + 1 FROM identity.memberships))"),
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


# --- Roles, profiles, places ------------------------------------------------------------

MUMBAI, LONDON = 9_000_001, 9_000_002  # synthetic GeoNames ids


@pytest.fixture(scope="module", autouse=True)
def places() -> None:
    # taxonomy is read-only for the app role; tests write it as the owner, like the loader.
    with create_engine(settings.migration_database_url).begin() as c:
        c.execute(text("INSERT INTO taxonomy.places (geonames_id, name, ascii_name, country_code,"
                       " lat, lon, population, timezone, search_names) VALUES"
                       " (:m, 'Mumbai', 'Mumbai', 'IN', 19.07, 72.88, 12000000, 'Asia/Kolkata',"
                       "  '|mumbai|mumbai|bombay|'),"
                       " (:l, 'London', 'London', 'GB', 51.5, -0.12, 9000000, 'Europe/London',"
                       "  '|london|london|')"
                       " ON CONFLICT DO NOTHING"), {"m": MUMBAI, "l": LONDON})


def test_custom_roles(client: TestClient) -> None:
    ws = make_workspace(permissions=ADMIN)
    sign_in(client, ws["user"])
    body = {"name": "Sourcer", "scope": "team", "permissions": ["sourcing.run", "candidates.view"]}
    role_id = client.post("/roles", json=body).json()
    role = next(r for r in client.get("/roles").json() if r["id"] == role_id)
    assert role["permissions"] == ["candidates.view", "sourcing.run"] and role["member_count"] == 0
    assert client.post("/roles", json=body).json()["detail"] == "name_taken"
    bad = client.post("/roles", json={**body, "name": "X", "permissions": ["root"]})
    assert bad.json()["detail"] == "unknown_permission"
    edited = client.put(f"/roles/{role_id}", json={**body, "permissions": ["candidates.view"]})
    assert edited.status_code == 204
    other = add_member(ws["tenant"])
    client.patch(f"/members/{other}", json={"role_id": role_id})
    assert client.delete(f"/roles/{role_id}").json()["detail"] == "in_use"
    client.patch(f"/members/{other}", json={"role_id": str(ws["role"])})
    assert client.delete(f"/roles/{role_id}").status_code == 204


def test_built_in_roles_edit_and_reset(client: TestClient) -> None:
    ws = make_workspace(permissions=ADMIN)
    with tenant_session(ws["tenant"]) as s:
        for key, (name, scope, perms) in BUILT_IN_ROLES.items():
            s.execute(text("INSERT INTO identity.roles (id, tenant_id, name, system_key,"
                           " permissions, scope) VALUES (:id, :t, :n, :k, :p, :s)"),
                      {"id": uuid7(), "t": ws["tenant"], "n": name, "k": key,
                       "p": sorted(set(perms)),
                       "s": scope})
    sign_in(client, ws["user"])
    roles = {r["system_key"]: r for r in client.get("/roles").json()}
    hm = roles["hiring_manager"]
    body = {"name": "Interviewer", "scope": "team", "permissions": ["feedback.give"]}
    assert client.put(f"/roles/{hm['id']}", json=body).status_code == 204
    assert client.delete(f"/roles/{hm['id']}").json()["detail"] == "built_in"
    assert client.post(f"/roles/{hm['id']}/reset").status_code == 204
    reset = next(r for r in client.get("/roles").json() if r["id"] == hm["id"])
    assert (reset["name"], reset["permissions"]) == (hm["name"], hm["permissions"])
    admin = roles["tenant_admin"]
    assert client.put(f"/roles/{admin['id']}", json=body).json()["detail"] == "locked"


def test_roles_need_permission_and_stay_in_their_tenant(client: TestClient) -> None:
    a = make_workspace(permissions=ADMIN)
    b = make_workspace(permissions=ADMIN)
    body = {"name": "Mine", "scope": "tenant", "permissions": []}
    sign_in(client, b["user"])
    b_role = client.post("/roles", json=body).json()
    client.post("/auth/logout")
    sign_in(client, a["user"])
    assert client.put(f"/roles/{b_role}", json=body).status_code == 404
    assert client.delete(f"/roles/{b_role}").status_code == 404
    assert client.post(f"/roles/{b_role}/reset").status_code == 404
    client.post("/auth/logout")
    sign_in(client, add_member(a["tenant"]))
    assert client.post("/roles", json=body).status_code == 403


def test_invite_with_location_and_member_numbers(
    client: TestClient, outbox: list[tuple[str, str]]  # noqa: F811
) -> None:
    ws = make_workspace(permissions=ADMIN)
    sign_in(client, ws["user"])
    invitee = f"{uuid7()}@example.com"
    r = client.post("/invites", json={"email": invitee, "role_id": str(ws["role"]),
                                      "full_name": "New Person", "place_id": MUMBAI,
                                      "timezone": "Asia/Kolkata"})
    assert r.status_code == 202
    person = next(m for m in client.get("/members").json() if m["email"] == invitee)
    assert person["number"] == 2 and person["full_name"] == "New Person"
    assert person["place"]["name"] == "Mumbai" and person["timezone"] == "Asia/Kolkata"
    # The admin may fix the name until they join, and move them.
    fix = client.patch(f"/members/{person['user_id']}",
                       json={"full_name": "New P.", "place_id": LONDON,
                             "timezone": "Europe/London"})
    assert fix.status_code == 204
    bad_tz = client.patch(f"/members/{person['user_id']}", json={"timezone": "Mars/Base"})
    assert bad_tz.status_code == 422
    no_place = client.patch(f"/members/{person['user_id']}", json={"place_id": 1})
    assert no_place.status_code == 404
    # An existing member can't be invited again, and their name is theirs.
    other = add_member(ws["tenant"])
    again = client.post("/invites", json={"email": email_of(other), "role_id": str(ws["role"])})
    assert again.json()["detail"] == "already_member"
    rename = client.patch(f"/members/{other}", json={"full_name": "Someone Else"})
    assert rename.json()["detail"] == "has_account"
    token = token_from(outbox[0][1])
    client.post("/auth/logout")
    details = client.post("/auth/invite/details", json={"token": token}).json()
    assert details["full_name"] == "New P."


def test_own_profile_and_place_search(client: TestClient) -> None:
    ws = make_workspace()
    sign_in(client, ws["user"])
    assert [p["name"] for p in client.get("/places", params={"q": "mum"}).json()] == ["Mumbai"]
    assert [p["name"] for p in client.get("/places", params={"q": "Bomb"}).json()] == ["Mumbai"]
    assert client.get("/places", params={"q": "%"}).json() == []
    r = client.patch("/me/profile", json={"full_name": "Renamed", "place_id": LONDON,
                                          "timezone": "Europe/London", "scope": "tenant",
                             "reach_bu_ids": []})
    assert r.status_code == 204
    me = client.get("/me").json()
    assert me["user"]["full_name"] == "Renamed"
    assert me["profile"] == {"number": 1, "place": {"id": LONDON, "name": "London",
                                                    "country_code": "GB",
                                                    "timezone": "Europe/London"},
                             "timezone": "Europe/London", "scope": "tenant",
                             "reach_bu_ids": []}


# --- Data access (role scope, PRD §3.2) --------------------------------------------------

def scoped_member(tenant: UUID, scope: str, bu_id: str | None = None) -> UUID:
    """A member whose role manages BUs and teams, limited to `scope`."""
    user = add_member(tenant)
    with tenant_session(tenant) as s:
        s.execute(text("UPDATE identity.roles SET scope = :s, permissions = :p WHERE id ="
                       " (SELECT role_id FROM identity.memberships WHERE user_id = :u)"),
                  {"s": scope, "p": ["bu.manage", "teams.manage"], "u": user})
        s.execute(text("UPDATE identity.memberships SET bu_id = :b WHERE user_id = :u"),
                  {"b": bu_id, "u": user})
    return user


def test_business_unit_scope_limits_changes(client: TestClient) -> None:
    ws = make_workspace(permissions=ADMIN)
    sign_in(client, ws["user"])
    eng = client.post("/business-units", json={"name": "Engineering"}).json()["id"]
    sales = client.post("/business-units", json={"name": "Sales"}).json()["id"]
    sales_team = client.post("/teams", json={"name": "Sales team", "bu_id": sales}).json()["id"]
    client.post("/auth/logout")

    sign_in(client, scoped_member(ws["tenant"], "bu", eng))
    web = client.post("/business-units", json={"name": "Web", "parent_id": eng})
    assert web.status_code == 201
    assert client.post("/business-units", json={"name": "Top"}).status_code == 403
    assert client.patch(f"/business-units/{sales}", json={"name": "x"}).status_code == 403
    reach = {b["name"]: b["can_manage"] for b in client.get("/business-units").json()}
    assert reach == {"Engineering": True, "Web": True, "Sales": False}
    mine = client.post("/teams", json={"name": "Platform", "bu_id": eng})
    assert mine.status_code == 201
    assert client.post("/teams", json={"name": "No unit"}).status_code == 403
    assert client.post("/teams", json={"name": "S", "bu_id": sales}).status_code == 403
    assert client.put(f"/teams/{sales_team}", json={"name": "x"}).status_code == 403
    moved = client.put(f"/teams/{mine.json()['id']}", json={"name": "Platform", "bu_id": sales})
    assert moved.status_code == 403
    assert client.delete(f"/teams/{sales_team}").status_code == 403


def test_team_scope_edits_only_own_teams(client: TestClient) -> None:
    ws = make_workspace(permissions=ADMIN)
    lead = scoped_member(ws["tenant"], "team")
    sign_in(client, ws["user"])
    own = client.post("/teams", json={"name": "Own", "member_ids": [str(lead)]}).json()["id"]
    other = client.post("/teams", json={"name": "Other"}).json()["id"]
    client.post("/auth/logout")
    sign_in(client, lead)
    body = {"name": "Own", "member_ids": [str(lead)]}
    assert client.put(f"/teams/{own}", json=body).status_code == 200
    assert client.put(f"/teams/{other}", json={"name": "x"}).status_code == 403
    assert client.post("/teams", json={"name": "New"}).status_code == 403
    assert {t["name"]: t["can_manage"] for t in client.get("/teams").json()} == {
        "Own": True, "Other": False}


def test_member_business_unit(client: TestClient) -> None:
    ws = make_workspace(permissions=ADMIN)
    other = add_member(ws["tenant"])
    sign_in(client, ws["user"])
    eng = client.post("/business-units", json={"name": "Engineering"}).json()["id"]
    assert client.patch(f"/members/{other}", json={"bu_id": eng}).status_code == 204
    person = next(m for m in client.get("/members").json() if m["user_id"] == str(other))
    assert person["bu_id"] == eng
    # A unit someone belongs to can't be deleted from under them.
    assert client.delete(f"/business-units/{eng}").json()["detail"] == "in_use"
    assert client.patch(f"/members/{other}", json={"bu_id": None}).status_code == 204
    assert client.delete(f"/business-units/{eng}").status_code == 204


def test_people_managers_grant_only_what_they_hold(
    client: TestClient, outbox: list[tuple[str, str]]  # noqa: F811
) -> None:
    ws = make_workspace(permissions=ADMIN)
    sign_in(client, ws["user"])
    eng = client.post("/business-units", json={"name": "Engineering"}).json()["id"]
    sales = client.post("/business-units", json={"name": "Sales"}).json()["id"]
    admin = client.get("/roles").json()[0]["id"]  # the workspace's own "Admin" role
    hr = client.post("/roles", json={"name": "HR", "scope": "bu",
                                     "permissions": ["users.manage"]}).json()
    coordinator, in_sales = add_member(ws["tenant"]), add_member(ws["tenant"])
    assert client.patch(f"/members/{coordinator}",
                        json={"role_id": hr, "bu_id": eng}).status_code == 204
    assert client.patch(f"/members/{in_sales}", json={"bu_id": sales}).status_code == 204
    client.post("/auth/logout")

    sign_in(client, coordinator)
    # Not a role with more permissions or a wider scope than their own...
    invite = {"email": f"{uuid7()}@example.com", "bu_id": eng}
    assert client.post("/invites", json={**invite, "role_id": admin}).status_code == 403
    assert client.post("/invites", json={**invite, "role_id": hr}).status_code == 202
    # ...and only people inside their reach.
    assert client.post("/invites", json={**invite, "email": f"{uuid7()}@example.com",
                                         "role_id": hr, "bu_id": sales}).status_code == 403
    assert client.patch(f"/members/{in_sales}", json={"timezone": "UTC"}).status_code == 403
