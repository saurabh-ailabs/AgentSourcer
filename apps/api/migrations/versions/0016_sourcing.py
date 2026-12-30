"""Sourcing (PRD §7, SOURCING_AI_SPEC): briefs, runs, live progress, matches.

Bank-only runs for now (Stages A, E, F). External sources, deep review and feedback-learned
weights (sourcing.score_weights) come with their own steps.

Revision ID: 0016
Revises: 0015
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA IF NOT EXISTS sourcing;
    GRANT USAGE ON SCHEMA sourcing TO app;

    CREATE TABLE sourcing.briefs (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      job_id uuid NOT NULL,
      version int NOT NULL CHECK (version > 0),
      content_hash bytea NOT NULL,
      content jsonb NOT NULL,
      fairness_flags jsonb NOT NULL DEFAULT '[]',
      edited_by uuid,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (job_id, version),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE
    );

    CREATE TABLE sourcing.runs (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      job_id uuid NOT NULL,
      brief_id uuid NOT NULL,
      kind text NOT NULL DEFAULT 'sourcing' CHECK (kind IN ('sourcing', 'applicant_scoring')),
      depth text NOT NULL CHECK (depth IN ('bank', 'standard', 'deep')),
      requested_count int NOT NULL CHECK (requested_count BETWEEN 1 AND 200),
      connectors text[] NOT NULL DEFAULT '{}',
      status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'paused', 'completed', 'cancelled', 'failed')),
      current_step text,
      stage_counts jsonb NOT NULL DEFAULT '{}',
      caps jsonb NOT NULL DEFAULT '{}',
      ai_used boolean NOT NULL DEFAULT false,
      cost_estimate numeric(10,4) NOT NULL DEFAULT 0,
      cost_actual numeric(10,4),
      llm_tokens bigint NOT NULL DEFAULT 0,
      started_by uuid,
      created_at timestamptz NOT NULL DEFAULT now(),
      started_at timestamptz,
      finished_at timestamptz,
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, brief_id) REFERENCES sourcing.briefs (tenant_id, id)
    );
    CREATE INDEX ON sourcing.runs (tenant_id, job_id, created_at DESC);
    CREATE INDEX ON sourcing.runs (status) WHERE status IN ('queued', 'running');

    CREATE TABLE sourcing.run_events (
      id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      run_id uuid NOT NULL,
      step text NOT NULL,
      data jsonb,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, run_id) REFERENCES sourcing.runs (tenant_id, id) ON DELETE CASCADE
    );
    CREATE INDEX ON sourcing.run_events (run_id, id);

    CREATE TABLE sourcing.matches (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      run_id uuid NOT NULL,
      profile_id uuid NOT NULL REFERENCES bank.profiles ON DELETE CASCADE,
      candidate_id uuid,
      rank int NOT NULL,
      final_score smallint NOT NULL CHECK (final_score BETWEEN 0 AND 100),
      feature_score smallint NOT NULL CHECK (feature_score BETWEEN 0 AND 100),
      llm_score smallint CHECK (llm_score BETWEEN 0 AND 100),
      features jsonb NOT NULL,
      coverage jsonb NOT NULL DEFAULT '[]',
      reasons jsonb NOT NULL DEFAULT '[]',
      concerns jsonb NOT NULL DEFAULT '[]',
      source_connectors text[] NOT NULL DEFAULT '{bank}',
      decision text NOT NULL DEFAULT 'pending'
        CHECK (decision IN ('pending', 'accepted', 'rejected', 'saved')),
      decision_reason text CHECK (decision_reason IN ('too_junior', 'too_senior',
        'missing_skill', 'wrong_location', 'wrong_background', 'other')),
      decided_by uuid,
      decided_at timestamptz,
      pipeline_entry_id uuid,
      UNIQUE (run_id, profile_id),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, run_id) REFERENCES sourcing.runs (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE
    );
    CREATE INDEX ON sourcing.matches (tenant_id, run_id, rank);
    CREATE INDEX ON sourcing.matches (tenant_id, candidate_id);
    """)
    for table in ("sourcing.briefs", "sourcing.runs", "sourcing.run_events", "sourcing.matches"):
        op.execute(tenant_table(table))
    op.execute("GRANT USAGE ON SEQUENCE sourcing.run_events_id_seq TO app;")


def downgrade() -> None:
    op.execute("DROP SCHEMA sourcing CASCADE;")
