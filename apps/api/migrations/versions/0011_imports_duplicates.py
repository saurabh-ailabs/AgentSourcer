"""Excel/CSV import, per-workspace duplicate rules and candidate change history
(PRD §6.4; DATA_MODEL §7, §8)

bank: the workspace's duplicate rules and a field-by-field history of candidate changes;
intake: import jobs, remembered column mappings, and imported rows waiting on a duplicate
decision.

Revision ID: 0011
Revises: 0010
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Which fields must all match for two records to be the same person. A list of rules;
    -- any one rule matching is a duplicate. No row: the defaults in bank/service.py.
    CREATE TABLE bank.duplicate_rules (
      tenant_id uuid PRIMARY KEY REFERENCES identity.tenants,
      rules jsonb NOT NULL,
      updated_by uuid NOT NULL,
      updated_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, updated_by) REFERENCES identity.memberships (tenant_id, user_id)
    );

    -- Old and new value of every field an update replaced. Email and phone values are kept
    -- encrypted (old_encrypted/new_encrypted), the rest as text. source_ref: the import row
    -- that made the change, so it can be undone.
    CREATE TABLE bank.candidate_changes (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      field text NOT NULL CHECK (field IN ('full_name', 'current_title', 'current_company',
        'location', 'experience', 'email', 'phone', 'link')),
      old_value text,
      new_value text,
      old_encrypted bytea,
      new_encrypted bytea,
      key_id smallint,
      source text NOT NULL CHECK (source IN ('excel', 'manual')),
      source_ref uuid,
      changed_by uuid NOT NULL,
      changed_at timestamptz NOT NULL DEFAULT now(),
      reverted_at timestamptz,
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, changed_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON bank.candidate_changes (tenant_id, candidate_id, changed_at DESC);
    CREATE INDEX ON bank.candidate_changes (source_ref) WHERE source_ref IS NOT NULL;

    CREATE TABLE intake.import_jobs (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      kind text NOT NULL CHECK (kind IN ('excel')),
      file_id uuid NOT NULL,
      target text NOT NULL CHECK (target IN ('job', 'event', 'bank')),
      target_job_id uuid,
      target_event_id uuid,
      status text NOT NULL CHECK (status IN ('uploading', 'reading', 'mapping', 'validating',
        'ready', 'importing', 'done', 'failed')),
      error text,
      headers jsonb,
      column_mapping jsonb,
      -- Preview: row numbers and error codes only, never cell values.
      row_errors jsonb,
      total int NOT NULL DEFAULT 0,
      valid int NOT NULL DEFAULT 0,
      processed int NOT NULL DEFAULT 0,
      added int NOT NULL DEFAULT 0,
      duplicates int NOT NULL DEFAULT 0,
      failed int NOT NULL DEFAULT 0,
      error_file_id uuid,
      created_by uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      finished_at timestamptz,
      UNIQUE (tenant_id, id),
      CHECK ((target = 'job') = (target_job_id IS NOT NULL) OR target = 'event'),
      CHECK ((target = 'event') = (target_event_id IS NOT NULL)),
      FOREIGN KEY (tenant_id, file_id) REFERENCES core.files (tenant_id, id),
      FOREIGN KEY (tenant_id, error_file_id) REFERENCES core.files (tenant_id, id),
      FOREIGN KEY (tenant_id, target_job_id) REFERENCES workspace.jobs (tenant_id, id),
      FOREIGN KEY (tenant_id, target_event_id) REFERENCES workspace.events (tenant_id, id),
      FOREIGN KEY (tenant_id, created_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON intake.import_jobs (tenant_id, created_at DESC);

    -- Remembered per workspace (PRD §6.4): the same header row maps the same way next time.
    CREATE TABLE intake.column_mappings (
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      header_signature bytea NOT NULL,
      mapping jsonb NOT NULL,
      updated_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, header_signature)
    );

    -- An imported row that matched a candidate already in the workspace; it waits for a
    -- person to approve (update that candidate and add them to the job) or skip it. The row
    -- itself is encrypted: it holds names, emails and phones.
    CREATE TABLE intake.import_rows (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      import_job_id uuid NOT NULL,
      row_number int NOT NULL,
      data_encrypted bytea NOT NULL,
      key_id smallint NOT NULL,
      job_id uuid,
      candidate_id uuid NOT NULL,
      reason text NOT NULL CHECK (reason IN ('email', 'phone', 'link', 'name')),
      status text NOT NULL CHECK (status IN ('pending', 'approved', 'skipped')),
      pipeline_entry_id uuid,
      decided_by uuid,
      decided_at timestamptz,
      FOREIGN KEY (tenant_id, import_job_id) REFERENCES intake.import_jobs (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id),
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, decided_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON intake.import_rows (import_job_id, row_number);
    """)
    for table in ("bank.duplicate_rules", "bank.candidate_changes", "intake.import_jobs",
                  "intake.column_mappings", "intake.import_rows"):
        op.execute(tenant_table(table))


def downgrade() -> None:
    op.execute("""
    DROP TABLE intake.import_rows, intake.column_mappings, intake.import_jobs,
      bank.candidate_changes, bank.duplicate_rules;
    """)
