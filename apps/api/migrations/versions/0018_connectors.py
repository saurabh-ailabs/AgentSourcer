"""External sources (PRD §9, SOURCING_AI_SPEC §4, DATA_MODEL §7, §11): per-workspace
connector settings (a GitHub token, encrypted) and where each sourced profile came from.

Revision ID: 0018
Revises: 0017
"""

from alembic import op

from migrations.rls import shared_table

revision = "0018"
down_revision = "0017"


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA connectors;
    GRANT USAGE ON SCHEMA connectors TO app, shared_writer;

    -- tenant_id NULL = a platform default (none yet).
    CREATE TABLE connectors.connector_configs (
      id uuid PRIMARY KEY,
      tenant_id uuid REFERENCES identity.tenants,
      connector_key text NOT NULL CHECK (connector_key IN ('github', 'stackexchange', 'orcid')),
      enabled boolean NOT NULL DEFAULT true,
      credentials_encrypted bytea,
      key_id smallint,
      last4 text,
      settings jsonb NOT NULL DEFAULT '{}',
      daily_query_share int,
      updated_by uuid,
      updated_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE UNIQUE INDEX ON connectors.connector_configs (tenant_id, connector_key)
      NULLS NOT DISTINCT;

    -- Where a profile came from (§9.5: source and legal basis). tenant_id NULL: a profile in
    -- the common bank, written by shared_writer.
    CREATE TABLE bank.source_records (
      id uuid PRIMARY KEY,
      tenant_id uuid,
      profile_id uuid NOT NULL REFERENCES bank.profiles ON DELETE CASCADE,
      connector_key text NOT NULL,
      external_id text NOT NULL,
      url text,
      fetched_at timestamptz NOT NULL DEFAULT now(),
      raw jsonb NOT NULL DEFAULT '{}',
      licence_can_share boolean NOT NULL,
      retention_until date,
      FOREIGN KEY (tenant_id, profile_id) REFERENCES bank.profiles (tenant_id, id)
        ON DELETE CASCADE
    );
    CREATE UNIQUE INDEX ON bank.source_records (tenant_id, connector_key, external_id)
      NULLS NOT DISTINCT;
    CREATE INDEX ON bank.source_records (profile_id);
    CREATE INDEX ON bank.source_records (retention_until);
    """)
    op.execute(shared_table("connectors.connector_configs"))
    op.execute(shared_table("bank.source_records"))


def downgrade() -> None:
    op.execute("""
    DROP TABLE bank.source_records;
    DROP SCHEMA connectors CASCADE;
    """)
