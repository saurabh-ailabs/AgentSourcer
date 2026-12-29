"""identity: platform admins open any tenant (PRD §5.1) and switch shared-index access (§8.2).

A platform admin who opens a tenant gets a membership there (Tenant admin role, via_platform),
so every table's member FKs and permission checks work unchanged; requests made through it are
audited in that tenant. Listing tenants and the switch go through SECURITY DEFINER functions
that check identity.platform_admins, because RLS hides other tenants from the app role.

Revision ID: 0014
Revises: 0013
"""

from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE identity.tenants ADD COLUMN shared_bank_access boolean NOT NULL DEFAULT false;
    ALTER TABLE identity.memberships ADD COLUMN via_platform boolean NOT NULL DEFAULT false;

    DROP FUNCTION identity.user_workspaces(uuid);
    CREATE FUNCTION identity.user_workspaces(p_user_id uuid)
    RETURNS TABLE (tenant_id uuid, name text, slug citext, theme_key text, via_platform boolean)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, identity AS $$
      SELECT t.id, t.name, t.slug, t.theme_key, m.via_platform
      FROM identity.memberships m
      JOIN identity.tenants t ON t.id = m.tenant_id
      WHERE m.user_id = p_user_id AND m.status = 'active' AND t.status = 'active'
      ORDER BY t.name
    $$;
    REVOKE ALL ON FUNCTION identity.user_workspaces(uuid) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION identity.user_workspaces(uuid) TO app;

    CREATE FUNCTION identity.platform_tenants(p_user_id uuid)
    RETURNS TABLE (id uuid, name text, slug citext, status text, shared_bank_access boolean,
                   members bigint, created_at timestamptz)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, identity AS $$
      SELECT t.id, t.name, t.slug, t.status, t.shared_bank_access,
             (SELECT count(*) FROM identity.memberships m
               WHERE m.tenant_id = t.id AND m.status = 'active' AND NOT m.via_platform),
             t.created_at
      FROM identity.tenants t
      WHERE EXISTS (SELECT 1 FROM identity.platform_admins a WHERE a.user_id = p_user_id)
      ORDER BY t.name
    $$;
    REVOKE ALL ON FUNCTION identity.platform_tenants(uuid) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION identity.platform_tenants(uuid) TO app;

    CREATE FUNCTION identity.platform_set_shared_bank(p_user_id uuid, p_tenant_id uuid,
                                                      p_on boolean)
    RETURNS boolean
    LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, identity AS $$
      UPDATE identity.tenants SET shared_bank_access = p_on, updated_at = now()
      WHERE id = p_tenant_id
        AND EXISTS (SELECT 1 FROM identity.platform_admins a WHERE a.user_id = p_user_id)
      RETURNING true
    $$;
    REVOKE ALL ON FUNCTION identity.platform_set_shared_bank(uuid, uuid, boolean) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION identity.platform_set_shared_bank(uuid, uuid, boolean) TO app;
    """)


def downgrade() -> None:
    op.execute("""
    DROP FUNCTION identity.platform_set_shared_bank(uuid, uuid, boolean);
    DROP FUNCTION identity.platform_tenants(uuid);
    DROP FUNCTION identity.user_workspaces(uuid);
    CREATE FUNCTION identity.user_workspaces(p_user_id uuid)
    RETURNS TABLE (tenant_id uuid, name text, slug citext, theme_key text)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, identity AS $$
      SELECT t.id, t.name, t.slug, t.theme_key
      FROM identity.memberships m
      JOIN identity.tenants t ON t.id = m.tenant_id
      WHERE m.user_id = p_user_id AND m.status = 'active' AND t.status = 'active'
      ORDER BY t.name
    $$;
    REVOKE ALL ON FUNCTION identity.user_workspaces(uuid) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION identity.user_workspaces(uuid) TO app;
    ALTER TABLE identity.memberships DROP COLUMN via_platform;
    ALTER TABLE identity.tenants DROP COLUMN shared_bank_access;
    """)
