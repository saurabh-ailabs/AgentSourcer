"""AI explanations for people already in a job (PRD §6.5 Match insight, SOURCING_AI_SPEC §7.2):
the same rerank as sourcing, asked for on demand. Kept so credits are spent once; ignored when
the job's brief or the profile changed since.

Revision ID: 0020
Revises: 0019
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0020"
down_revision = "0019"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE sourcing.explanations (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      job_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      status text NOT NULL CHECK (status IN ('pending', 'done', 'failed')),
      brief_hash bytea,
      llm_score smallint,
      coverage jsonb NOT NULL DEFAULT '[]',
      reasons jsonb NOT NULL DEFAULT '[]',
      concerns jsonb NOT NULL DEFAULT '[]',
      requested_by uuid,
      created_at timestamptz NOT NULL DEFAULT now(),
      done_at timestamptz,
      UNIQUE (job_id, candidate_id),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE
    );
    """)
    op.execute(tenant_table("sourcing.explanations"))


def downgrade() -> None:
    op.execute("DROP TABLE sourcing.explanations")
