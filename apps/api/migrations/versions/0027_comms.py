"""Candidate communication (PRD §15, DATA_MODEL §14.2): each recruiter's connected mailbox,
email templates, outreach sequences, and the messages sent and received.

Emails go out through the recruiter's own Gmail or Microsoft 365 mailbox; 'test' is a local
mailbox that delivers to Mailpit and is refused once the app is served over https.
Messages and enrollments go with their candidate (ON DELETE CASCADE, PRD §9.5).

Revision ID: 0027
Revises: 0026
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0027"
down_revision = "0026"

OLD = ("'run_finished', 'import_finished', 'mention', 'candidate_moved', 'sla_breached',"
       " 'quota_80', 'quota_100', 'new_applicant', 'candidate_clash'")
NEW = OLD + ", 'candidate_replied'"
CHECKS = [("notifications.notifications", "notifications_type_check"),
          ("notifications.preferences", "preferences_type_check"),
          ("notifications.tenant_defaults", "tenant_defaults_type_check")]


def _types(values: str) -> str:
    return "".join(f"ALTER TABLE {t} DROP CONSTRAINT {c};"
                   f" ALTER TABLE {t} ADD CONSTRAINT {c} CHECK (type IN ({values}));"
                   for t, c in CHECKS)


def upgrade() -> None:
    op.execute(f"""
    CREATE SCHEMA comms;
    GRANT USAGE ON SCHEMA comms TO app;

    -- One per member. tokens_encrypted: the provider's access and refresh tokens (AES-GCM).
    CREATE TABLE comms.mailbox_connections (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      user_id uuid NOT NULL,
      provider text NOT NULL CHECK (provider IN ('google', 'microsoft', 'test')),
      email text NOT NULL,
      tokens_encrypted bytea,
      key_id smallint,
      scopes text[] NOT NULL DEFAULT '{{}}',
      status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired', 'revoked')),
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      UNIQUE (tenant_id, user_id),
      FOREIGN KEY (tenant_id, user_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    {tenant_table("comms.mailbox_connections")}

    CREATE TABLE comms.email_templates (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      name text NOT NULL,
      subject text NOT NULL,
      body text NOT NULL,
      visibility text NOT NULL CHECK (visibility IN ('tenant', 'private')),
      owner_id uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, owner_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    {tenant_table("comms.email_templates")}

    CREATE TABLE comms.sequences (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      name text NOT NULL,
      owner_id uuid NOT NULL,
      active boolean NOT NULL DEFAULT true,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, owner_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    {tenant_table("comms.sequences")}

    CREATE TABLE comms.sequence_steps (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      sequence_id uuid NOT NULL,
      position smallint NOT NULL CHECK (position >= 1),
      delay_days smallint NOT NULL CHECK (delay_days BETWEEN 0 AND 90),
      template_id uuid NOT NULL,
      UNIQUE (tenant_id, sequence_id, position),
      FOREIGN KEY (tenant_id, sequence_id) REFERENCES comms.sequences (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, template_id) REFERENCES comms.email_templates (tenant_id, id)
    );
    {tenant_table("comms.sequence_steps")}

    CREATE TABLE comms.sequence_enrollments (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      sequence_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      job_id uuid,
      mailbox_id uuid NOT NULL,
      status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed',
        'stopped_reply', 'stopped_manual', 'failed')),
      next_step_position smallint,
      next_send_at timestamptz,
      enrolled_by uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, sequence_id) REFERENCES comms.sequences (tenant_id, id),
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id),
      FOREIGN KEY (tenant_id, mailbox_id) REFERENCES comms.mailbox_connections (tenant_id, id),
      FOREIGN KEY (tenant_id, enrolled_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON comms.sequence_enrollments (next_send_at) WHERE status = 'active';
    -- One running sequence per candidate, so nobody gets two at once.
    CREATE UNIQUE INDEX ON comms.sequence_enrollments (tenant_id, candidate_id)
      WHERE status = 'active';
    {tenant_table("comms.sequence_enrollments")}

    -- No full bodies: a preview is enough for the timeline; the mailbox keeps the rest.
    CREATE TABLE comms.messages (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      job_id uuid,
      mailbox_id uuid,
      enrollment_id uuid,
      sent_by uuid,
      direction text NOT NULL CHECK (direction IN ('outbound', 'inbound')),
      provider_message_id text,
      thread_id text,
      subject text,
      body_preview text,
      status text NOT NULL CHECK (status IN ('queued', 'sent', 'failed', 'received')),
      sent_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id),
      FOREIGN KEY (tenant_id, mailbox_id) REFERENCES comms.mailbox_connections (tenant_id, id)
        ON DELETE SET NULL (mailbox_id),
      FOREIGN KEY (tenant_id, enrollment_id) REFERENCES comms.sequence_enrollments (tenant_id, id)
        ON DELETE SET NULL (enrollment_id),
      FOREIGN KEY (tenant_id, sent_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON comms.messages (tenant_id, candidate_id, created_at DESC);
    CREATE INDEX ON comms.messages (thread_id);
    CREATE UNIQUE INDEX ON comms.messages (tenant_id, mailbox_id, provider_message_id);
    {tenant_table("comms.messages")}

    {_types(NEW)}
    """)


def downgrade() -> None:
    op.execute(f"""
    DELETE FROM notifications.notifications WHERE type = 'candidate_replied';
    DELETE FROM notifications.preferences WHERE type = 'candidate_replied';
    DELETE FROM notifications.tenant_defaults WHERE type = 'candidate_replied';
    {_types(OLD)}
    DROP SCHEMA comms CASCADE;
    """)
