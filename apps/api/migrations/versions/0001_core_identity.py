"""core + identity schemas (DATA_MODEL §4, §5)

Revision ID: 0001
Revises:
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA core;
    CREATE SCHEMA identity;
    GRANT USAGE ON SCHEMA core, identity TO app;

    -- NULL when no tenant is set, so tenant tables return no rows instead of erroring.
    CREATE FUNCTION core.current_tenant_id() RETURNS uuid LANGUAGE sql STABLE AS
      $$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;

    -- Global tables (no tenant, no RLS; DATA_MODEL §2.3) ------------------------------
    CREATE TABLE identity.users (
      id uuid PRIMARY KEY,
      email citext NOT NULL UNIQUE,
      full_name text NOT NULL,
      password_hash text,
      status text NOT NULL CHECK (status IN ('invited', 'active', 'deactivated')),
      locale text NOT NULL DEFAULT 'en',
      last_login_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE TABLE identity.user_identities (
      id uuid PRIMARY KEY,
      user_id uuid NOT NULL REFERENCES identity.users,
      provider text NOT NULL,
      subject text NOT NULL,
      UNIQUE (provider, subject)
    );
    CREATE TABLE identity.auth_tokens (
      id uuid PRIMARY KEY,
      user_id uuid NOT NULL REFERENCES identity.users,
      purpose text NOT NULL CHECK (purpose IN ('magic_link', 'invite', 'password_reset')),
      token_hash bytea NOT NULL UNIQUE,
      expires_at timestamptz NOT NULL,
      used_at timestamptz
    );
    CREATE TABLE identity.platform_admins (
      user_id uuid PRIMARY KEY REFERENCES identity.users,
      created_at timestamptz NOT NULL DEFAULT now()
    );

    -- Tenants: the row is the tenant, so its policy keys on id ------------------------
    CREATE TABLE identity.tenants (
      id uuid PRIMARY KEY,
      name text NOT NULL,
      slug citext NOT NULL UNIQUE,
      status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'closed')),
      region text NOT NULL,
      default_timezone text NOT NULL,
      default_currency char(3) NOT NULL,
      logo_file_id uuid,
      clash_rule text NOT NULL DEFAULT 'warn' CHECK (clash_rule IN ('warn', 'block')),
      clash_block_days int NOT NULL DEFAULT 14,
      theme_key text CHECK (theme_key IN ('indigo', 'ocean', 'violet', 'graphite', 'plum')),
      plan_code text,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE identity.tenants ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.tenants FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant_isolation ON identity.tenants
      USING (id = core.current_tenant_id()) WITH CHECK (id = core.current_tenant_id());

    CREATE TABLE identity.sessions (
      id uuid PRIMARY KEY,
      user_id uuid NOT NULL REFERENCES identity.users,
      active_tenant_id uuid REFERENCES identity.tenants,
      created_at timestamptz NOT NULL DEFAULT now(),
      expires_at timestamptz NOT NULL,
      revoked_at timestamptz,
      ip inet,
      user_agent text
    );

    GRANT SELECT, INSERT, UPDATE ON identity.users, identity.tenants TO app;
    GRANT SELECT, INSERT, UPDATE, DELETE
      ON identity.user_identities, identity.auth_tokens, identity.sessions TO app;
    GRANT SELECT ON identity.platform_admins TO app;

    -- core.files ----------------------------------------------------------------------
    CREATE TABLE core.files (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      storage_key text NOT NULL UNIQUE,
      filename text NOT NULL,
      mime_type text NOT NULL,
      size_bytes bigint NOT NULL,
      sha256 bytea NOT NULL,
      purpose text NOT NULL
        CHECK (purpose IN ('resume', 'jd', 'import', 'export', 'logo', 'attachment', 'report')),
      uploaded_by uuid REFERENCES identity.users,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id)
    );
    CREATE INDEX ON core.files (tenant_id, sha256);
    ALTER TABLE identity.tenants ADD FOREIGN KEY (id, logo_file_id)
      REFERENCES core.files (tenant_id, id);

    -- Tenant tables -------------------------------------------------------------------
    CREATE TABLE identity.roles (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      name text NOT NULL,
      system_key text CHECK (system_key IN
        ('tenant_admin', 'recruitment_lead', 'recruiter', 'hiring_manager', 'viewer')),
      permissions text[] NOT NULL DEFAULT '{}',
      scope text NOT NULL CHECK (scope IN ('tenant', 'bu', 'team', 'own_assigned')),
      UNIQUE (tenant_id, id),
      UNIQUE (tenant_id, name)
    );

    CREATE TABLE identity.memberships (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      user_id uuid NOT NULL REFERENCES identity.users,
      role_id uuid NOT NULL,
      status text NOT NULL CHECK (status IN ('invited', 'active', 'deactivated')),
      invited_by uuid REFERENCES identity.users,
      joined_at timestamptz,
      digest_email boolean NOT NULL DEFAULT false,
      UNIQUE (tenant_id, id),
      UNIQUE (tenant_id, user_id),
      FOREIGN KEY (tenant_id, role_id) REFERENCES identity.roles (tenant_id, id)
    );
    CREATE INDEX ON identity.memberships (user_id);

    CREATE TABLE identity.business_units (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      name text NOT NULL,
      parent_id uuid,
      UNIQUE (tenant_id, id),
      UNIQUE NULLS NOT DISTINCT (tenant_id, parent_id, name),
      FOREIGN KEY (tenant_id, parent_id) REFERENCES identity.business_units (tenant_id, id)
    );
    -- One level of nesting only: a parent must itself be top-level.
    CREATE FUNCTION identity.bu_one_level() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.parent_id IS NOT NULL AND (
           EXISTS (SELECT 1 FROM identity.business_units
                   WHERE id = NEW.parent_id AND parent_id IS NOT NULL)
        OR EXISTS (SELECT 1 FROM identity.business_units WHERE parent_id = NEW.id)) THEN
        RAISE EXCEPTION 'business units nest one level only';
      END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER bu_one_level BEFORE INSERT OR UPDATE ON identity.business_units
      FOR EACH ROW EXECUTE FUNCTION identity.bu_one_level();

    CREATE TABLE identity.teams (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      name text NOT NULL,
      bu_id uuid,
      lead_user_id uuid,
      UNIQUE (tenant_id, id),
      UNIQUE (tenant_id, name),
      FOREIGN KEY (tenant_id, bu_id) REFERENCES identity.business_units (tenant_id, id),
      FOREIGN KEY (tenant_id, lead_user_id) REFERENCES identity.memberships (tenant_id, user_id)
    );

    CREATE TABLE identity.team_members (
      tenant_id uuid NOT NULL,
      team_id uuid NOT NULL,
      user_id uuid NOT NULL,
      PRIMARY KEY (team_id, user_id),
      FOREIGN KEY (tenant_id, team_id) REFERENCES identity.teams (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, user_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON identity.team_members (tenant_id, user_id);

    CREATE TABLE identity.sso_connections (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      type text NOT NULL CHECK (type IN ('saml', 'oidc')),
      email_domains text[] NOT NULL,
      config_encrypted bytea NOT NULL,
      key_id text NOT NULL,
      enabled boolean NOT NULL DEFAULT true,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id)
    );

    CREATE TABLE identity.support_access_grants (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      platform_user_id uuid NOT NULL REFERENCES identity.users,
      granted_by uuid NOT NULL,
      reason text NOT NULL,
      expires_at timestamptz NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, granted_by) REFERENCES identity.memberships (tenant_id, user_id)
    );

    -- Insert-only, partitioned by month. shortcut: one DEFAULT partition; add monthly
    -- partitions when the table grows (DATA_MODEL §17).
    CREATE TABLE identity.audit_log (
      id bigint GENERATED ALWAYS AS IDENTITY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      actor_type text NOT NULL
        CHECK (actor_type IN ('user', 'system', 'platform_support', 'api_key')),
      actor_id uuid,
      action text NOT NULL,
      object_type text,
      object_id uuid,
      metadata jsonb NOT NULL DEFAULT '{}',
      ip inet,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (id, created_at)
    ) PARTITION BY RANGE (created_at);
    CREATE TABLE identity.audit_log_default PARTITION OF identity.audit_log DEFAULT;
    CREATE INDEX ON identity.audit_log (tenant_id, created_at DESC);
    CREATE INDEX ON identity.audit_log (tenant_id, actor_id, created_at);
    CREATE INDEX ON identity.audit_log (tenant_id, object_type, object_id);

    CREATE TABLE identity.quotas (
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      metric text NOT NULL CHECK (metric IN ('seats', 'sourcing_runs', 'search_queries',
        'llm_tokens', 'contact_lookups', 'external_credits')),
      period text NOT NULL CHECK (period IN ('day', 'month')),
      limit_value bigint NOT NULL,
      PRIMARY KEY (tenant_id, metric, period)
    );

    CREATE TABLE identity.usage_counters (
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      metric text NOT NULL,
      period_start date NOT NULL,
      used bigint NOT NULL DEFAULT 0,
      PRIMARY KEY (tenant_id, metric, period_start)
    );
    """)
    for table in (
        "core.files",
        "identity.roles",
        "identity.memberships",
        "identity.business_units",
        "identity.teams",
        "identity.team_members",
        "identity.sso_connections",
        "identity.support_access_grants",
        "identity.quotas",
        "identity.usage_counters",
    ):
        op.execute(tenant_table(table))
    op.execute(tenant_table("identity.audit_log", grants="SELECT, INSERT"))
    # Partitions are queried through the parent, but force RLS on them too in case one is
    # addressed directly.
    op.execute(tenant_table("identity.audit_log_default", grants="SELECT"))


def downgrade() -> None:
    op.execute("DROP SCHEMA identity, core CASCADE")
