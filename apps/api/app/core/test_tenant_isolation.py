"""Tenant isolation (PRD G4): RLS on every tenant table, cross-tenant reads/writes blocked."""

from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core.db import engine
from app.core.tenant import tenant_session


def make_tenant() -> tuple[UUID, UUID]:
    """A tenant with one role. Returns (tenant_id, role_id)."""
    tenant_id, role_id = uuid7(), uuid7()
    with tenant_session(tenant_id) as s:
        s.execute(
            text(
                "INSERT INTO identity.tenants (id, name, slug, region, default_timezone,"
                " default_currency) VALUES (:id, 'Test', :slug, 'in', 'Asia/Kolkata', 'INR')"
            ),
            {"id": tenant_id, "slug": f"t-{tenant_id}"},
        )
        s.execute(
            text(
                "INSERT INTO identity.roles (id, tenant_id, name, scope)"
                " VALUES (:id, :t, 'Recruiter', 'tenant')"
            ),
            {"id": role_id, "t": tenant_id},
        )
    return tenant_id, role_id


def test_every_tenant_table_has_forced_rls_and_a_policy() -> None:
    with engine.connect() as conn:
        missing = conn.execute(
            text("""
            SELECT n.nspname || '.' || c.relname
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id'
              AND NOT a.attisdropped
            WHERE c.relkind IN ('r', 'p')
              AND n.nspname NOT IN ('pg_catalog', 'information_schema')
              AND NOT (c.relrowsecurity AND c.relforcerowsecurity
                       AND EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid))
            """)
        ).scalars().all()
        checked = conn.execute(
            text("SELECT count(*) FROM pg_attribute WHERE attname = 'tenant_id'")
        ).scalar_one()
    assert checked > 0
    assert missing == []


def test_tenant_sees_only_its_own_rows() -> None:
    a, role_a = make_tenant()
    b, role_b = make_tenant()
    with tenant_session(a) as s:
        assert s.execute(text("SELECT id FROM identity.roles")).scalars().all() == [role_a]
        assert s.execute(text("SELECT id FROM identity.tenants")).scalars().all() == [a]
        by_id = s.execute(text("SELECT 1 FROM identity.roles WHERE id = :id"), {"id": role_b})
        assert by_id.first() is None
        updated = s.execute(
            text("UPDATE identity.roles SET name = 'x' WHERE id = :id"), {"id": role_b}
        )
        assert updated.rowcount == 0  # type: ignore[attr-defined]
        renamed = s.execute(
            text("UPDATE identity.tenants SET name = 'x' WHERE id = :id"), {"id": b}
        )
        assert renamed.rowcount == 0  # type: ignore[attr-defined]


def test_cannot_write_a_row_for_another_tenant() -> None:
    a, _ = make_tenant()
    b, _ = make_tenant()
    with pytest.raises(ProgrammingError, match="row-level security"), tenant_session(a) as s:
        s.execute(
            text(
                "INSERT INTO identity.roles (id, tenant_id, name, scope)"
                " VALUES (:id, :t, 'Sneaky', 'tenant')"
            ),
            {"id": uuid7(), "t": b},
        )


def test_composite_fk_blocks_links_to_another_tenants_row() -> None:
    a, _ = make_tenant()
    _, role_b = make_tenant()
    user_id = uuid7()
    with pytest.raises(IntegrityError), tenant_session(a) as s:
        s.execute(
            text(
                "INSERT INTO identity.users (id, email, full_name, status)"
                " VALUES (:id, :email, 'Test User', 'active')"
            ),
            {"id": user_id, "email": f"{user_id}@example.test"},
        )
        s.execute(
            text(
                "INSERT INTO identity.memberships (id, tenant_id, user_id, role_id, status)"
                " VALUES (:id, :t, :u, :r, 'active')"
            ),
            {"id": uuid7(), "t": a, "u": user_id, "r": role_b},
        )


def test_no_tenant_set_sees_nothing() -> None:
    make_tenant()
    with Session(engine) as s:
        assert s.execute(text("SELECT count(*) FROM identity.roles")).scalar_one() == 0


def test_audit_log_is_insert_only() -> None:
    a, _ = make_tenant()
    with tenant_session(a) as s:
        s.execute(
            text(
                "INSERT INTO identity.audit_log (tenant_id, actor_type, action)"
                " VALUES (:t, 'system', 'test')"
            ),
            {"t": a},
        )
    with pytest.raises(ProgrammingError, match="permission denied"), tenant_session(a) as s:
        s.execute(text("DELETE FROM identity.audit_log"))


def test_business_units_nest_one_level_only() -> None:
    a, _ = make_tenant()
    top, child = uuid7(), uuid7()
    insert = text(
        "INSERT INTO identity.business_units (id, tenant_id, name, parent_id)"
        " VALUES (:id, :t, :name, :parent)"
    )
    with tenant_session(a) as s:
        s.execute(insert, {"id": top, "t": a, "name": "Top", "parent": None})
        s.execute(insert, {"id": child, "t": a, "name": "Child", "parent": top})
    with pytest.raises(DBAPIError, match="one level only"), tenant_session(a) as s:
        s.execute(insert, {"id": uuid7(), "t": a, "name": "Grandchild", "parent": child})
