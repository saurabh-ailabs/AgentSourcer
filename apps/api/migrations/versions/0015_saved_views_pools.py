"""Saved searches (workspace.saved_views, PRD §6.6, §8.5) and talent pools (bank, §8.5).

Alerts are in-app counts for now: a saved search with alert_enabled shows how many matching
candidates were added since its owner last opened it (seen_at). The notifications module
(bell, email, digest; §5.7) will reuse them.

Revision ID: 0015
Revises: 0014
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE workspace.saved_views (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      owner_id uuid NOT NULL,
      scope text NOT NULL CHECK (scope IN ('job', 'event', 'bank')),
      scope_id uuid,
      name text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
      filters jsonb NOT NULL,
      columns jsonb,
      shared_team_id uuid,
      alert_enabled boolean NOT NULL DEFAULT false,
      seen_at timestamptz NOT NULL DEFAULT now(),
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, owner_id) REFERENCES identity.memberships (tenant_id, user_id),
      FOREIGN KEY (tenant_id, shared_team_id) REFERENCES identity.teams (tenant_id, id)
        ON DELETE SET NULL (shared_team_id)
    );
    CREATE INDEX ON workspace.saved_views (tenant_id, scope, owner_id);
    CREATE INDEX ON workspace.saved_views (tenant_id, shared_team_id)
      WHERE shared_team_id IS NOT NULL;

    CREATE TABLE bank.talent_pools (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      name citext NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
      owner_id uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, name),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, owner_id) REFERENCES identity.memberships (tenant_id, user_id)
    );

    CREATE TABLE bank.talent_pool_members (
      tenant_id uuid NOT NULL,
      pool_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      added_by uuid NOT NULL,
      added_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (pool_id, candidate_id),
      FOREIGN KEY (tenant_id, pool_id) REFERENCES bank.talent_pools (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, added_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON bank.talent_pool_members (tenant_id, candidate_id);
    """)
    for table in ("workspace.saved_views", "bank.talent_pools", "bank.talent_pool_members"):
        op.execute(tenant_table(table))


def downgrade() -> None:
    op.execute("DROP TABLE bank.talent_pool_members; DROP TABLE bank.talent_pools;"
               " DROP TABLE workspace.saved_views;")
