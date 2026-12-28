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


def set_role(tenant: UUID, user: UUID, scope: str, permissions: list[str]) -> None:
    with tenant_session(tenant) as s:
        s.execute(text("UPDATE identity.roles SET scope = :s, permissions = :p WHERE id ="
                       " (SELECT role_id FROM identity.memberships WHERE user_id = :u)"),
                  {"s": scope, "p": permissions, "u": user})


def test_templates_and_versions(client: TestClient) -> None:
    ws = make_workspace(permissions=EDIT)
    sign_in(client, ws["user"])
    keys = [t["key"] for t in client.get("/process-templates").json()]
    assert keys == ["standard_tech", "campus", "volume", "executive"]
    p = client.post("/processes", json={"name": "Tech", "visibility": "tenant",
                                        "template": "standard_tech"}).json()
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
    p = client.post("/processes", json={"name": "Blank", "visibility": "tenant"}).json()
    body = as_body(p)
    body["stages"][0]["statuses"].append({"name": "Done", "category": "completed",
                                          "is_default": True})
    assert client.put(f"/processes/{p['id']}", json=body).status_code == 422  # two defaults
    body["stages"] = []
    assert client.put(f"/processes/{p['id']}", json=body).status_code == 422
    bad = client.post("/processes", json={"name": "x", "visibility": "bu"})
    assert bad.status_code == 422  # shared with a BU needs the BU
    assert client.post("/processes", json={"name": "x", "visibility": "tenant",
                                           "template": "nope"}).status_code == 404


def test_archive_and_restore(client: TestClient) -> None:
    ws = make_workspace(permissions=EDIT)
    sign_in(client, ws["user"])
    p = client.post("/processes", json={"name": "Old", "visibility": "tenant"}).json()
    assert client.delete(f"/processes/{p['id']}").status_code == 204
    assert client.get("/processes").json() == []
    assert client.post(f"/processes/{p['id']}/restore").status_code == 204
    assert [x["name"] for x in client.get("/processes").json()] == ["Old"]


def test_sharing_and_edit_rights(client: TestClient) -> None:
    ws = make_workspace(permissions=EDIT)
    recruiter, outsider = add_member(ws["tenant"]), add_member(ws["tenant"])
    set_role(ws["tenant"], recruiter, "team", ["processes.edit"])
    set_role(ws["tenant"], outsider, "team", ["processes.edit"])
    sign_in(client, ws["user"])
    team = client.post("/teams", json={"name": "A", "member_ids": [str(recruiter)]}).json()
    shared = client.post("/processes", json={"name": "Team A", "visibility": "team",
                                             "team_id": team["id"]}).json()
    private = client.post("/processes", json={"name": "Mine", "visibility": "private"}).json()
    everyone = client.post("/processes", json={"name": "All", "visibility": "tenant"}).json()
    client.post("/auth/logout")

    sign_in(client, recruiter)
    seen = {p["name"]: p["can_edit"] for p in client.get("/processes").json()}
    assert seen == {"All": False, "Team A": True}  # edits what's shared with their team
    assert client.get(f"/processes/{private['id']}").status_code == 404
    assert client.put(f"/processes/{everyone['id']}", json=as_body(everyone)).status_code == 403
    own = client.post("/processes", json={"name": "Own", "visibility": "private"}).json()
    assert own["can_edit"]
    client.post("/auth/logout")

    sign_in(client, outsider)
    assert [p["name"] for p in client.get("/processes").json()] == ["All"]
    assert client.get(f"/processes/{shared['id']}").status_code == 404


def test_other_tenants_processes_are_not_found(client: TestClient) -> None:
    a = make_workspace(permissions=EDIT)
    b = make_workspace(permissions=EDIT)
    sign_in(client, b["user"])
    p = client.post("/processes", json={"name": "B", "visibility": "tenant"}).json()
    b_bu = client.post("/business-units", json={"name": "B unit"}).json()
    client.post("/auth/logout")
    sign_in(client, a["user"])
    assert client.get(f"/processes/{p['id']}").status_code == 404
    assert client.put(f"/processes/{p['id']}", json=as_body(p)).status_code == 404
    assert client.delete(f"/processes/{p['id']}").status_code == 404
    assert client.get("/processes").json() == []
    # Sharing with another tenant's business unit is refused.
    foreign = client.post("/processes", json={"name": "x", "visibility": "bu",
                                              "bu_id": b_bu["id"]})
    assert foreign.status_code == 404


def test_needs_permission(client: TestClient) -> None:
    ws = make_workspace()
    sign_in(client, ws["user"])
    assert client.get("/processes").status_code == 200
    assert client.post("/processes", json={"name": "x", "visibility": "tenant"}).status_code == 403
