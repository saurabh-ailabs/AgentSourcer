"""Sourcing: Find more (a run continues its parent) and weights learned from decisions
(SOURCING_AI_SPEC §7.6, DATA_MODEL §10).

Revision ID: 0017
Revises: 0016
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0017"
down_revision = "0016"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE sourcing.runs ADD COLUMN parent_run_id uuid,
      ADD FOREIGN KEY (tenant_id, parent_run_id) REFERENCES sourcing.runs (tenant_id, id)
        ON DELETE CASCADE;

    CREATE TABLE sourcing.score_weights (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      job_id uuid,  -- NULL: the workspace default (nightly learning, later)
      weights jsonb NOT NULL,
      decisions int NOT NULL DEFAULT 0,  -- accepts + rejects counted so far
      updated_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE
    );
    CREATE UNIQUE INDEX ON sourcing.score_weights (tenant_id, job_id) NULLS NOT DISTINCT;
    """)
    op.execute(tenant_table("sourcing.score_weights"))


def downgrade() -> None:
    op.execute("""
    DROP TABLE sourcing.score_weights;
    ALTER TABLE sourcing.runs DROP COLUMN parent_run_id;
    """)
