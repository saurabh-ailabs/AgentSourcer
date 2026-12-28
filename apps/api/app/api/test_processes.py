"""Recruitment processes: templates, versions, sharing, edit rights. Synthetic data only."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.test_auth import browser, make_workspace
from app.api.test_org import add_member, sign_in
from app.core.tenant import tenant_session

EDIT = ("processes.edit", "bu.manage", "teams.manage")


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def as_body(p: dict[str, Any]) -> dict[str, Any]:
    """A process response turned back into a save request."""
    keep = ("name", "description", "visibility", "bu_id", "team_id")
    return {**{k: p[k] for k in keep}, "stages": [
        {k: st[k] for k in ("name", "type", "color", "sla_days")}
        | {"statuses": [{k: su[k] for k in ("name", "category", "is_default")}
                        for su in st["statuses"]]}
        for st in p["stages"]]}


ONE_STAGE = [{"name": "New", "type": "sourced", "color": "slate",
              "statuses": [{"name": "Pending", "category": "not_started", "is_default": True}]}]


def create(client: TestClient, body: dict[str, Any]) -> Any:
    """Nothing exists until the first save, which sends the whole process."""
    return client.post("/processes", json={"stages": ONE_STAGE, **body})


def set_role(tenant: UUID, user: UUID, scope: str, permissions: list[str]) -> None:
    with tenant_session(tenant) as s:
        s.execute(text("UPDATE identity.roles SET scope = :s, permissions = :p WHERE id ="
                       " (SELECT role_id FROM identity.memberships WHERE user_id = :u)"),
                  {"s": scope, "p": permissions, "u": user})


def test_templates_and_versions(client: TestClient) -> None:
    ws = make_workspace(permissions=EDIT)
    sign_in(client, ws["user"])
    templates = client.get("/process-templates").json()
    assert [t["key"] for t in templates] == ["standard_tech", "campus", "volume", "executive"]
    assert client.get("/processes").json() == []  # picking a template saves nothing
    p = create(client, {"name": "Tech", "visibility": "tenant",
                        "stages": templates[0]["stages"]}).json()
    assert p["version"] == 1 and p["stages"][0]["name"] == "Sourced" and p["can_edit"]
    # Renaming only keeps the version; changing stages makes a new one.
    renamed = client.put(f"/processes/{p['id']}", json={**as_body(p), "name": "Tech hiring"})
    assert renamed.json()["version"] == 1
    body = as_body(renamed.json())
    body["stages"] = list(reversed(body["stages"]))
    reordered = client.put(f"/processes/{p['id']}", json=body).json()
    assert reordered["version"] == 2 and reordered["stages"][0]["name"] == "Rejected"
    with tenant_session(ws["tenant"]) as s:
        assert s.execute(text("SELECT count(*) FROM workspace.process_versions"
                              " WHERE process_id = :p"), {"p": p["id"]}).scalar_one() == 2
        actions = s.execute(text("SELECT action FROM identity.audit_log WHERE object_id = :p"
                                 " ORDER BY id"), {"p": p["id"]}).scalars().all()
    assert actions == ["process.created", "process.updated", "process.updated"]


def test_stage_rules(client: TestClient) -> None:
    ws = make_workspace(permissions=EDIT)
    sign_in(client, ws["user"])
    p = create(client, {"name": "Blank", "visibility": "tenant"}).json()
    body = as_body(p)
    body["stages"][0]["statuses"].append({"name": "Done", "category": "completed",
                                          "is_default": True})
    assert client.put(f"/processes/{p['id']}", json=body).status_code == 422  # two defaults
    body["stages"] = []
    assert client.put(f"/processes/{p['id']}", json=body).status_code == 422
    bad = create(client, {"name": "x", "visibility": "bu"})
    assert bad.status_code == 422  # shared with a BU needs the BU
    assert create(client, {"name": "x", "visibility": "tenant", "stages": []}).status_code == 422


def test_archive_and_restore(client: TestClient) -> None:
    ws = make_workspace(permissions=EDIT)
    sign_in(client, ws["user"])
    p = create(client, {"name": "Old", "visibility": "tenant"}).json()
    assert p["status"] == "unused" and p["job_count"] == 0
    assert client.delete(f"/processes/{p['id']}").status_code == 204
    # Archived processes stay listed (with their status) and can't be edited until restored.
    assert [x["status"] for x in client.get("/processes").json()] == ["archived"]
    assert client.put(f"/processes/{p['id']}", json=as_body(p)).status_code == 403
    assert client.post(f"/processes/{p['id']}/restore").status_code == 204
    assert [x["status"] for x in client.get("/processes").json()] == ["unused"]


def test_history(client: TestClient) -> None:
    ws = make_workspace(permissions=EDIT)
    sign_in(client, ws["user"])
    two = ONE_STAGE + [{**ONE_STAGE[0], "name": "Screen"}]
    p = create(client, {"name": "H", "visibility": "tenant", "stages": two}).json()
    client.put(f"/processes/{p['id']}", json=as_body(p))  # no change: no entry
    body = {**as_body(p), "name": "H2", "visibility": "private"}
    body["stages"] = [{**body["stages"][1], "sla_days": 5}, {**body["stages"][0], "name": "Fresh"}]
    client.put(f"/processes/{p['id']}", json=body)
    client.delete(f"/processes/{p['id']}")
    h = client.get(f"/processes/{p['id']}/history").json()
    assert [(e["action"], e["version"]) for e in h] == [
        ("archived", None), ("updated", 2), ("created", 1)]
    assert h[1]["fields"] == ["name", "sharing"]
    assert {(c["kind"], c["stage"]) for c in h[1]["changes"]} == {
        ("added", "Fresh"), ("removed", "New"), ("changed", "Screen")}
    assert h[2]["actor_name"] and h[2]["changes"] == []


def test_sharing_and_edit_rights(client: TestClient) -> None:
    ws = make_workspace(permissions=EDIT)
    recruiter, outsider = add_member(ws["tenant"]), add_member(ws["tenant"])
    set_role(ws["tenant"], recruiter, "team", ["processes.edit"])
    set_role(ws["tenant"], outsider, "team", ["processes.edit"])
    sign_in(client, ws["user"])
    team = client.post("/teams", json={"name": "A", "member_ids": [str(recruiter)]}).json()
    shared = create(client, {"name": "Team A", "visibility": "team",
                             "team_id": team["id"]}).json()
    private = create(client, {"name": "Mine", "visibility": "private"}).json()
    everyone = create(client, {"name": "All", "visibility": "tenant"}).json()
    client.post("/auth/logout")

    sign_in(client, recruiter)
    seen = {p["name"]: p["can_edit"] for p in client.get("/processes").json()}
    assert seen == {"All": False, "Team A": True}  # edits what's shared with their team
    assert client.get(f"/processes/{private['id']}").status_code == 404
    assert client.put(f"/processes/{everyone['id']}", json=as_body(everyone)).status_code == 403
    own = create(client, {"name": "Own", "visibility": "private"}).json()
    assert own["can_edit"]
    client.post("/auth/logout")

    sign_in(client, outsider)
    assert [p["name"] for p in client.get("/processes").json()] == ["All"]
    assert client.get(f"/processes/{shared['id']}").status_code == 404


def test_other_tenants_processes_are_not_found(client: TestClient) -> None:
    a = make_workspace(permissions=EDIT)
    b = make_workspace(permissions=EDIT)
    sign_in(client, b["user"])
    p = create(client, {"name": "B", "visibility": "tenant"}).json()
    b_bu = client.post("/business-units", json={"name": "B unit"}).json()
    client.post("/auth/logout")
    sign_in(client, a["user"])
    assert client.get(f"/processes/{p['id']}").status_code == 404
    assert client.put(f"/processes/{p['id']}", json=as_body(p)).status_code == 404
    assert client.delete(f"/processes/{p['id']}").status_code == 404
    assert client.get(f"/processes/{p['id']}/history").status_code == 404
    assert client.get("/processes").json() == []
    # Sharing with another tenant's business unit is refused.
    foreign = create(client, {"name": "x", "visibility": "bu",
                              "bu_id": b_bu["id"]})
    assert foreign.status_code == 404


def test_needs_permission(client: TestClient) -> None:
    ws = make_workspace()
    sign_in(client, ws["user"])
    assert client.get("/processes").status_code == 200
    assert create(client, {"name": "x", "visibility": "tenant"}).status_code == 403
