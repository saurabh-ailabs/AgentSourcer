"""Careers page and applications (PRD §6.7, DATA_MODEL §9): the workspace's page settings,
which jobs are public with their apply questions, referral links, and applications. Plus
careers.page_for(slug) so a public visitor (no session) can find the workspace behind a
careers address.

Revision ID: 0022
Revises: 0021
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0022"
down_revision = "0021"


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA IF NOT EXISTS careers;
    GRANT USAGE ON SCHEMA careers TO app;

    -- shortcut: the address is the workspace slug (/careers/<slug>); a subdomain column comes
    -- with the careers domain.
    CREATE TABLE careers.settings (
      tenant_id uuid PRIMARY KEY REFERENCES identity.tenants,
      published boolean NOT NULL DEFAULT false,
      privacy_notice_url text CHECK (privacy_notice_url ~ '^https?://'),
      ai_notice_text text CHECK (length(ai_notice_text) <= 1000),  -- NULL: the default text
      updated_by uuid,
      updated_at timestamptz NOT NULL DEFAULT now()
    );

    CREATE TABLE careers.job_postings (
      tenant_id uuid NOT NULL,
      job_id uuid PRIMARY KEY,
      is_public boolean NOT NULL DEFAULT false,
      slug text NOT NULL CHECK (slug ~ '^[a-z0-9-]{1,80}$'),
      apply_questions jsonb NOT NULL DEFAULT '[]',
      published_at timestamptz,
      updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, slug),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE
    );

    CREATE TABLE careers.referral_links (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      job_id uuid NOT NULL,
      created_by uuid NOT NULL,
      token_hash bytea NOT NULL UNIQUE,
      created_at timestamptz NOT NULL DEFAULT now(),
      disabled_at timestamptz,
      UNIQUE (tenant_id, id),
      UNIQUE (job_id, created_by),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, created_by) REFERENCES identity.memberships (tenant_id, user_id)
    );

    -- The referrer is the link's member; their name and email are read from it, not copied.
    CREATE TABLE careers.applications (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      job_id uuid NOT NULL,
      candidate_id uuid,
      pipeline_entry_id uuid,
      source text NOT NULL CHECK (source IN ('careers', 'job_board', 'referral')),
      referral_link_id uuid,
      answers jsonb NOT NULL DEFAULT '[]',
      resume_file_id uuid,
      consent_version text NOT NULL,
      consented_at timestamptz NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, referral_link_id) REFERENCES careers.referral_links (tenant_id, id)
    );
    CREATE INDEX ON careers.applications (tenant_id, job_id, created_at);
    CREATE INDEX ON careers.applications (candidate_id);

    -- Public pages run before any tenant is known: this says which workspace a published
    -- careers address belongs to, and nothing else.
    CREATE FUNCTION careers.page_for(p_slug text)
      RETURNS TABLE (tenant_id uuid, name text, theme_key text)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, identity, careers AS $$
      SELECT t.id, t.name, t.theme_key FROM identity.tenants t
      JOIN careers.settings cs ON cs.tenant_id = t.id
      WHERE t.slug = p_slug AND t.status = 'active' AND cs.published
    $$;
    REVOKE ALL ON FUNCTION careers.page_for(text) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION careers.page_for(text) TO app;

    -- An applicant's resume fills in the details they didn't type (title, company...).
    ALTER TABLE bank.candidate_changes DROP CONSTRAINT candidate_changes_source_check,
      ADD CONSTRAINT candidate_changes_source_check
      CHECK (source IN ('excel', 'manual', 'resume'));
    """)
    op.execute(tenant_table("careers.settings", "SELECT, INSERT, UPDATE"))
    op.execute(tenant_table("careers.job_postings"))
    op.execute(tenant_table("careers.referral_links", "SELECT, INSERT, UPDATE"))
    op.execute(tenant_table("careers.applications"))


def downgrade() -> None:
    op.execute("""
    DELETE FROM bank.candidate_changes WHERE source = 'resume';
    ALTER TABLE bank.candidate_changes DROP CONSTRAINT candidate_changes_source_check,
      ADD CONSTRAINT candidate_changes_source_check CHECK (source IN ('excel', 'manual'));
    DROP SCHEMA careers CASCADE;
    """)
