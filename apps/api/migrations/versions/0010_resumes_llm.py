"""Resume upload and the LLM gateway (PRD §6.4, §8.4; DATA_MODEL §4, §7, §8, §12)

bank: experience, education, skills and resume files of a profile; intake: resume parses;
llm: call log, response cache and each workspace's own provider key.

Revision ID: 0010
Revises: 0009
"""

from alembic import op

from migrations.rls import shared_table, tenant_table

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- NULL until the browser's direct upload to storage is confirmed.
    ALTER TABLE core.files ADD COLUMN uploaded_at timestamptz;

    CREATE TABLE bank.profile_experiences (
      id uuid PRIMARY KEY,
      tenant_id uuid,
      profile_id uuid NOT NULL REFERENCES bank.profiles ON DELETE CASCADE,
      position smallint NOT NULL,
      company_name text NOT NULL,
      title text NOT NULL,
      start_date date,
      end_date date,
      is_current bool NOT NULL DEFAULT false,
      description text,
      FOREIGN KEY (tenant_id, profile_id) REFERENCES bank.profiles (tenant_id, id)
        ON DELETE CASCADE
    );
    CREATE INDEX ON bank.profile_experiences (profile_id);

    -- Stored for display; never scored (§7.8).
    CREATE TABLE bank.profile_educations (
      id uuid PRIMARY KEY,
      tenant_id uuid,
      profile_id uuid NOT NULL REFERENCES bank.profiles ON DELETE CASCADE,
      institution text NOT NULL,
      degree text,
      field text,
      start_year smallint,
      end_year smallint,
      FOREIGN KEY (tenant_id, profile_id) REFERENCES bank.profiles (tenant_id, id)
        ON DELETE CASCADE
    );
    CREATE INDEX ON bank.profile_educations (profile_id);

    CREATE TABLE bank.profile_skills (
      tenant_id uuid,
      profile_id uuid NOT NULL REFERENCES bank.profiles ON DELETE CASCADE,
      skill_id uuid NOT NULL REFERENCES taxonomy.skills,
      raw_label text NOT NULL,
      evidence text,
      source text NOT NULL CHECK (source IN ('resume', 'source_record', 'recruiter', 'inferred')),
      PRIMARY KEY (profile_id, skill_id),
      FOREIGN KEY (tenant_id, profile_id) REFERENCES bank.profiles (tenant_id, id)
        ON DELETE CASCADE
    );
    CREATE INDEX ON bank.profile_skills (skill_id, profile_id);

    CREATE TABLE bank.candidate_files (
      tenant_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      file_id uuid NOT NULL,
      kind text NOT NULL CHECK (kind IN ('resume', 'other')),
      version int NOT NULL,
      PRIMARY KEY (candidate_id, file_id),
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, file_id) REFERENCES core.files (tenant_id, id)
    );

    CREATE SCHEMA intake;
    GRANT USAGE ON SCHEMA intake TO app;

    -- One uploaded resume on its way to a candidate. Email and phone found in it are kept
    -- encrypted (contacts_encrypted) until the candidate is created, then cleared.
    CREATE TABLE intake.resume_parses (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      file_id uuid NOT NULL,
      job_id uuid,
      status text NOT NULL CHECK (status IN ('queued', 'parsed', 'needs_review', 'failed')),
      error text,
      language char(2),
      extracted jsonb,
      confidence jsonb,
      contacts_encrypted bytea,
      key_id smallint,
      method text CHECK (method IN ('rules', 'rules_llm')),
      candidate_id uuid,
      created_by uuid NOT NULL,
      reviewed_by uuid,
      reviewed_at timestamptz,
      dismissed_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, file_id) REFERENCES core.files (tenant_id, id),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id),
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE SET NULL (candidate_id),
      FOREIGN KEY (tenant_id, created_by) REFERENCES identity.memberships (tenant_id, user_id),
      FOREIGN KEY (tenant_id, reviewed_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON intake.resume_parses (tenant_id, status);
    CREATE INDEX ON intake.resume_parses (tenant_id, file_id);

    CREATE SCHEMA llm;
    GRANT USAGE ON SCHEMA llm TO app, shared_writer;

    -- Every provider call. Ids, counts and cost only: never prompts or outputs (no personal
    -- data in the call log). shortcut: one table, not monthly partitions; partition when
    -- it passes a few million rows.
    CREATE TABLE llm.llm_calls (
      id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      tenant_id uuid REFERENCES identity.tenants,
      task text NOT NULL,
      prompt_version text NOT NULL,
      provider text NOT NULL,
      model text NOT NULL,
      key_source text NOT NULL CHECK (key_source IN ('tenant', 'platform')),
      run_id uuid,
      input_tokens int NOT NULL DEFAULT 0,
      output_tokens int NOT NULL DEFAULT 0,
      cached_tokens int NOT NULL DEFAULT 0,
      cost_usd numeric(10,6) NOT NULL DEFAULT 0,
      latency_ms int NOT NULL DEFAULT 0,
      cache_hit bool NOT NULL,
      valid bool NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ON llm.llm_calls (tenant_id, created_at);
    CREATE INDEX ON llm.llm_calls (task, created_at);

    CREATE TABLE llm.llm_cache (
      key_hash bytea PRIMARY KEY,
      tenant_id uuid REFERENCES identity.tenants,
      task text NOT NULL,
      model text NOT NULL,
      response jsonb NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      expires_at timestamptz
    );
    CREATE INDEX ON llm.llm_cache (expires_at);

    -- A workspace's own provider key (AES-256-GCM, same keys as contacts). Without one the
    -- platform key from the environment is used.
    CREATE TABLE llm.provider_keys (
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      provider text NOT NULL CHECK (provider IN ('anthropic')),
      key_encrypted bytea NOT NULL,
      key_id smallint NOT NULL,
      last4 text NOT NULL,
      updated_by uuid NOT NULL,
      updated_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, provider),
      FOREIGN KEY (tenant_id, updated_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    """)
    for table in ("bank.profile_experiences", "bank.profile_educations", "bank.profile_skills",
                  "llm.llm_calls", "llm.llm_cache"):
        op.execute(shared_table(table))
    for table in ("bank.candidate_files", "intake.resume_parses", "llm.provider_keys"):
        op.execute(tenant_table(table))
    op.execute("GRANT USAGE ON SEQUENCE llm.llm_calls_id_seq TO app, shared_writer")


def downgrade() -> None:
    op.execute("""
    DROP SCHEMA llm CASCADE;
    DROP SCHEMA intake CASCADE;
    DROP TABLE bank.candidate_files, bank.profile_skills, bank.profile_educations,
      bank.profile_experiences;
    ALTER TABLE core.files DROP COLUMN uploaded_at;
    """)
