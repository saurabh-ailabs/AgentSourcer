"""Platform admin: list tenants, switch shared-bank access, open a tenant (audited), edit the
Tenant admin role. Synthetic data only."""

from collections.abc import Iterator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from uuid_utils.compat import uuid7

from app.api.test_auth import browser, make_workspace
from app.api.test_org import ADMIN, sign_in
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.identity.service import BUILT_IN_ROLES


@pytest.fixture
def client() -> Iterator[TestClient]:
    with browser() as c:
        yield c


def built_ins(tenant: UUID) -> dict[str, str]:
    with tenant_session(tenant) as s:
        for key, (name, scope, perms) in BUILT_IN_ROLES.items():
            s.execute(text("INSERT INTO identity.roles (id, tenant_id, name, system_key,"
                           " permissions, scope) VALUES (:id, :t, :n, :k, :p, :s)"),
                      {"id": uuid7(), "t": tenant, "n": name, "k": key, "p": sorted(set(perms)),
                       "s": scope})
        rows = s.execute(text("SELECT system_key, id FROM identity.roles"
                              " WHERE system_key IS NOT NULL")).all()
    return {r.system_key: str(r.id) for r in rows}


def make_platform_admin(user: UUID) -> None:
    with create_engine(settings.migration_database_url).begin() as c:
        c.execute(text("INSERT INTO identity.platform_admins (user_id) VALUES (:u)"), {"u": user})


def audit(tenant: UUID, action: str) -> list[dict[str, str]]:
    with tenant_session(tenant) as s:
        return list(s.execute(text("SELECT metadata FROM identity.audit_log WHERE action = :a"
                                   " ORDER BY created_at"), {"a": action}).scalars())


def test_only_platform_admins_reach_the_platform(client: TestClient) -> None:
    other = make_workspace(permissions=ADMIN)
    me = make_workspace(permissions=ADMIN)
    sign_in(client, me["user"])
    assert client.get("/me").json()["platform_admin"] is False
    assert client.get("/platform/tenants").status_code == 403
    assert client.post(f"/platform/tenants/{other['tenant']}/open").status_code == 403
    assert client.put(f"/platform/tenants/{other['tenant']}/shared-bank",
                      json={"shared_bank_access": True}).status_code == 403


def test_platform_admin_opens_a_tenant(client: TestClient) -> None:
    customer = make_workspace(permissions=ADMIN)
    roles = built_ins(customer["tenant"])
    mine = make_workspace(permissions=ADMIN)
    make_platform_admin(mine["user"])
    sign_in(client, mine["user"])
    assert client.get("/me").json()["platform_admin"] is True

    listed = {t["id"]: t for t in client.get("/platform/tenants").json()}
    row = listed[str(customer["tenant"])]
    assert row["shared_bank_access"] is False and row["members"] == 1
    assert client.put(f"/platform/tenants/{customer['tenant']}/shared-bank",
                      json={"shared_bank_access": True}).status_code == 204
    assert {t["id"]: t for t in client.get("/platform/tenants").json()}[
        str(customer["tenant"])]["shared_bank_access"] is True
    assert audit(customer["tenant"], "platform.shared_bank_changed") == [{"on": "true"}]
    assert client.post(f"/platform/tenants/{uuid7()}/open").status_code == 404

    assert client.post(f"/platform/tenants/{customer['tenant']}/open").status_code == 204
    me = client.get("/me").json()
    assert me["workspace"]["id"] == str(customer["tenant"]) and me["platform_access"] is True
    assert "users.manage" in me["permissions"]
    assert str(customer["tenant"]) not in [w["id"] for w in me["workspaces"]]  # not a member
    members = {m["user_id"]: m for m in client.get("/members?q=secret").json()}
    assert members[str(mine["user"])]["via_platform"] is True
    paths = [m["path"] for m in audit(customer["tenant"], "platform.request")]
    assert "/members" in paths and not any("secret" in p for p in paths)  # no query strings
    assert len(audit(customer["tenant"], "platform.opened")) == 1

    body = {"name": "Tenant admin", "scope": "tenant", "permissions": ["users.manage"]}
    assert client.put(f"/roles/{roles['tenant_admin']}", json=body).status_code == 204

    sign_in(client, customer["user"])  # the customer's own admin
    assert client.get("/me").json()["platform_access"] is False
    assert client.put(f"/roles/{roles['tenant_admin']}", json=body).json()["detail"] == "locked"
    change = client.patch(f"/members/{mine['user']}", json={"active": False})
    assert change.json()["detail"] == "platform_member"
    assert len(audit(customer["tenant"], "platform.request")) == len(paths) + 1  # PUT /roles

    sign_in(client, mine["user"])  # back in their own workspace: not audited there
    assert client.get("/me").json()["platform_access"] is False
    assert audit(mine["tenant"], "platform.request") == []
