"""bank: profiles, contacts, candidates; workspace: pipelines, stage moves, notes
(PRD §6.4, §8.3; DATA_MODEL §3.1, §6.4, §7)

Experience, education, skills, source records, files, merges and talent pools come with the
resume, talent bank and sourcing steps; summary, embedding and search columns with search.

Revision ID: 0009
Revises: 0008
"""

from alembic import op

from migrations.rls import shared_table, tenant_table

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA bank;
    GRANT USAGE ON SCHEMA bank TO app, shared_writer;

    -- Who the person is. tenant_id NULL = shared public index, else private to that tenant.
    CREATE TABLE bank.profiles (
      id uuid PRIMARY KEY,
      tenant_id uuid REFERENCES identity.tenants,
      shared_profile_id uuid REFERENCES bank.profiles,
      full_name text NOT NULL CHECK (full_name <> ''),
      headline text,
      current_title text,
      current_company text,
      location_place_id int REFERENCES taxonomy.places,
      country_code char(2),
      total_experience_months int CHECK (total_experience_months BETWEEN 0 AND 840),
      provenance jsonb NOT NULL DEFAULT '{}',
      last_refreshed_at timestamptz NOT NULL DEFAULT now(),
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id)
    );
    CREATE INDEX ON bank.profiles (tenant_id);
    CREATE INDEX ON bank.profiles USING gin (full_name gin_trgm_ops);
    CREATE INDEX ON bank.profiles (shared_profile_id) WHERE shared_profile_id IS NOT NULL;

    -- Child rows of a private profile carry its tenant (composite FK); shared rows (tenant_id
    -- NULL) skip that check and are written only by shared_writer.
    CREATE TABLE bank.profile_links (
      id uuid PRIMARY KEY,
      tenant_id uuid,
      profile_id uuid NOT NULL REFERENCES bank.profiles ON DELETE CASCADE,
      kind text NOT NULL CHECK (kind IN ('linkedin', 'github', 'stackoverflow', 'orcid',
        'website', 'portfolio', 'other')),
      url text NOT NULL,
      url_normalized text NOT NULL,
      FOREIGN KEY (tenant_id, profile_id) REFERENCES bank.profiles (tenant_id, id)
        ON DELETE CASCADE
    );
    CREATE INDEX ON bank.profile_links (profile_id);
    CREATE INDEX ON bank.profile_links (url_normalized);

    -- Email and phone: AES-256-GCM with a key id, plus an HMAC for lookups (§9.4, §15).
    CREATE TABLE bank.contact_points (
      id uuid PRIMARY KEY,
      tenant_id uuid,
      profile_id uuid NOT NULL REFERENCES bank.profiles ON DELETE CASCADE,
      kind text NOT NULL CHECK (kind IN ('email', 'phone')),
      value_encrypted bytea NOT NULL,
      key_id smallint NOT NULL,
      value_hmac bytea NOT NULL,
      is_primary bool NOT NULL DEFAULT false,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, profile_id) REFERENCES bank.profiles (tenant_id, id)
        ON DELETE CASCADE
    );
    CREATE INDEX ON bank.contact_points (value_hmac);
    CREATE INDEX ON bank.contact_points (profile_id);

    -- The tenant's overlay on a profile (shared or its own).
    CREATE TABLE bank.candidates (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      profile_id uuid NOT NULL REFERENCES bank.profiles,
      owner_id uuid NOT NULL,
      origin text NOT NULL CHECK (origin IN ('manual', 'resume', 'excel', 'sourcing', 'bank',
        'careers', 'job_board', 'referral', 'api', 'ats_import')),
      notice_period_days int CHECK (notice_period_days BETWEEN 0 AND 365),
      last_contacted_at timestamptz,
      created_by uuid,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      UNIQUE (tenant_id, profile_id),
      FOREIGN KEY (tenant_id, owner_id) REFERENCES identity.memberships (tenant_id, user_id),
      FOREIGN KEY (tenant_id, created_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON bank.candidates (tenant_id, owner_id);

    -- "Possible duplicate: merge or keep separate" (§6.4); kept_separate is remembered.
    CREATE TABLE bank.duplicate_suspects (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      profile_a_id uuid NOT NULL REFERENCES bank.profiles ON DELETE CASCADE,
      profile_b_id uuid NOT NULL REFERENCES bank.profiles ON DELETE CASCADE,
      score real NOT NULL,
      reason text NOT NULL CHECK (reason IN ('email', 'phone', 'link', 'name')),
      status text NOT NULL CHECK (status IN ('open', 'merged', 'kept_separate')),
      decided_by uuid,
      decided_at timestamptz,
      UNIQUE (tenant_id, profile_a_id, profile_b_id)
    );

    -- One candidate in one job (§6.3).
    CREATE TABLE workspace.pipeline_entries (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      job_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      stage_id uuid NOT NULL,
      status_id uuid NOT NULL,
      outcome text NOT NULL DEFAULT 'active' CHECK (outcome IN ('active', 'hired', 'rejected',
        'withdrawn')),
      source text NOT NULL CHECK (source IN ('manual', 'resume', 'excel', 'bank', 'sourcing',
        'careers', 'job_board', 'referral', 'api', 'ats_import')),
      source_ref text,
      added_by uuid,
      added_at timestamptz NOT NULL DEFAULT now(),
      stage_entered_at timestamptz NOT NULL DEFAULT now(),
      last_activity_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      UNIQUE (job_id, candidate_id),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id),
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id),
      FOREIGN KEY (tenant_id, stage_id) REFERENCES workspace.stages (tenant_id, id),
      FOREIGN KEY (tenant_id, status_id) REFERENCES workspace.statuses (tenant_id, id),
      FOREIGN KEY (tenant_id, added_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON workspace.pipeline_entries (tenant_id, job_id, stage_id);
    CREATE INDEX ON workspace.pipeline_entries (tenant_id, candidate_id)
      WHERE outcome = 'active';

    CREATE TABLE workspace.stage_moves (
      id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      tenant_id uuid NOT NULL,
      pipeline_entry_id uuid NOT NULL,
      from_stage_id uuid,
      from_status_id uuid,
      to_stage_id uuid NOT NULL,
      to_status_id uuid NOT NULL,
      moved_by uuid,
      moved_at timestamptz NOT NULL DEFAULT now(),
      note text,
      FOREIGN KEY (tenant_id, pipeline_entry_id) REFERENCES workspace.pipeline_entries
        (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, moved_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON workspace.stage_moves (tenant_id, pipeline_entry_id, moved_at);

    CREATE TABLE workspace.notes (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      pipeline_entry_id uuid,
      author_id uuid NOT NULL,
      body text NOT NULL CHECK (body <> ''),
      mentions uuid[] NOT NULL DEFAULT '{}',
      created_at timestamptz NOT NULL DEFAULT now(),
      edited_at timestamptz,
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, pipeline_entry_id) REFERENCES workspace.pipeline_entries
        (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, author_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON workspace.notes (tenant_id, candidate_id, created_at DESC);
    """)
    for table in ("bank.profiles", "bank.profile_links", "bank.contact_points"):
        op.execute(shared_table(table))
    for table in ("bank.candidates", "bank.duplicate_suspects", "workspace.pipeline_entries",
                  "workspace.stage_moves", "workspace.notes"):
        op.execute(tenant_table(table))
    op.execute("GRANT USAGE ON SEQUENCE workspace.stage_moves_id_seq TO app")


def downgrade() -> None:
    op.execute("""
    DROP TABLE workspace.notes, workspace.stage_moves, workspace.pipeline_entries;
    DROP SCHEMA bank CASCADE;
    """)
