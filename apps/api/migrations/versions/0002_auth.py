"""auth: session token hash, cross-tenant membership lookup for sign-in

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- The cookie holds a random token; only its SHA-256 is stored.
    ALTER TABLE identity.sessions ADD COLUMN token_hash bytea NOT NULL UNIQUE;

    -- An invite is for one workspace. Global table, so not named tenant_id (no RLS here).
    ALTER TABLE identity.auth_tokens
      ADD COLUMN invite_tenant_id uuid REFERENCES identity.tenants,
      ADD CHECK ((purpose = 'invite') = (invite_tenant_id IS NOT NULL));

    -- Sign-in must list a user's workspaces before any tenant is set, which RLS blocks.
    -- This owner-run function returns only that user's own memberships and nothing else.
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
    """)


def downgrade() -> None:
    op.execute("""
    DROP FUNCTION identity.user_workspaces(uuid);
    ALTER TABLE identity.auth_tokens DROP COLUMN invite_tenant_id;
    ALTER TABLE identity.sessions DROP COLUMN token_hash;
    """)
