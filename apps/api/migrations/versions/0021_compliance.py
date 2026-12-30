"""Privacy requests (PRD §9.5, DATA_MODEL §14.3): the block list that stops a deleted person
being added again, and a log of delete and export requests. Plus identity.tenant_ids() so the
nightly clean-up can visit each workspace.

Revision ID: 0021
Revises: 0020
"""

from alembic import op

from migrations.rls import shared_table, tenant_table

revision = "0021"
down_revision = "0020"


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA IF NOT EXISTS compliance;
    GRANT USAGE ON SCHEMA compliance TO app, shared_writer;

    CREATE TABLE compliance.suppression_list (
      id uuid PRIMARY KEY,
      tenant_id uuid REFERENCES identity.tenants,  -- NULL: every workspace (platform)
      kind text NOT NULL CHECK (kind IN ('email', 'phone', 'url')),
      value_hmac bytea NOT NULL,
      reason text NOT NULL CHECK (reason IN ('deleted', 'requested')),
      created_by uuid,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE NULLS NOT DISTINCT (tenant_id, kind, value_hmac)
    );

    CREATE TABLE compliance.data_requests (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      type text NOT NULL CHECK (type IN ('access', 'export', 'delete')),
      status text NOT NULL CHECK (status IN ('received', 'verifying', 'in_progress',
                                            'completed', 'rejected')),
      handled_by uuid,
      received_at timestamptz NOT NULL DEFAULT now(),
      due_at timestamptz NOT NULL DEFAULT now() + interval '30 days',
      completed_at timestamptz
    );
    CREATE INDEX ON compliance.data_requests (tenant_id, received_at DESC);

    CREATE FUNCTION identity.tenant_ids() RETURNS SETOF uuid
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, identity AS $$
      SELECT id FROM identity.tenants WHERE status = 'active'
    $$;
    REVOKE ALL ON FUNCTION identity.tenant_ids() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION identity.tenant_ids() TO app;
    """)
    op.execute(shared_table("compliance.suppression_list"))
    op.execute(tenant_table("compliance.data_requests", "SELECT, INSERT"))


def downgrade() -> None:
    op.execute("""
    DROP FUNCTION identity.tenant_ids();
    DROP SCHEMA compliance CASCADE;
    """)
