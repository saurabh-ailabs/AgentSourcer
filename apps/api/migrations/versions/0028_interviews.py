"""Interviews (PRD §15 calendar integration, DATA_MODEL §14.2): booked on the organiser's
Google or Microsoft calendar through their connected mailbox, with a Google Meet or Teams
link, a pasted link, a place or a phone call.

An interview goes with its candidate and with their place in the job (ON DELETE CASCADE).

Revision ID: 0028
Revises: 0027
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0028"
down_revision = "0027"


def upgrade() -> None:
    op.execute(f"""
    CREATE TABLE comms.interviews (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      job_id uuid NOT NULL,
      pipeline_entry_id uuid NOT NULL,
      mailbox_id uuid,
      organizer_id uuid NOT NULL,
      title text NOT NULL,
      starts_at timestamptz NOT NULL,
      ends_at timestamptz NOT NULL,
      interviewer_ids uuid[] NOT NULL DEFAULT '{{}}',
      invite_candidate boolean NOT NULL,
      meeting text NOT NULL CHECK (meeting IN ('google_meet', 'teams', 'link', 'in_person',
        'phone')),
      location_or_link text,
      notes text,
      calendar_event_id text,
      status text NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'completed',
        'cancelled', 'no_show')),
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      CHECK (ends_at > starts_at),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id),
      FOREIGN KEY (tenant_id, pipeline_entry_id) REFERENCES workspace.pipeline_entries
        (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, mailbox_id) REFERENCES comms.mailbox_connections (tenant_id, id)
        ON DELETE SET NULL (mailbox_id),
      FOREIGN KEY (tenant_id, organizer_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON comms.interviews (tenant_id, candidate_id, starts_at DESC);
    CREATE INDEX ON comms.interviews (tenant_id, starts_at) WHERE status = 'scheduled';
    {tenant_table("comms.interviews")}
    """)


def downgrade() -> None:
    op.execute("DROP TABLE comms.interviews;")
