"""Candidate self-service portal (PRD §15, DATA_MODEL §14.2): a recruiter emails a private
link; the candidate confirms their details, opens an assessment and says they've finished it,
and picks one of the interview times offered. Finishing updates their status in the job.

The link's token is stored only as a hash. An invite goes with the candidate's place in the
job (ON DELETE CASCADE). Replaces the planned comms.portal_tokens.

Revision ID: 0029
Revises: 0028
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0029"
down_revision = "0028"

OLD = ("'run_finished', 'import_finished', 'mention', 'candidate_moved', 'sla_breached',"
       " 'quota_80', 'quota_100', 'new_applicant', 'candidate_clash', 'candidate_replied'")
NEW = OLD + ", 'portal_step'"
CHECKS = [("notifications.notifications", "notifications_type_check"),
          ("notifications.preferences", "preferences_type_check"),
          ("notifications.tenant_defaults", "tenant_defaults_type_check")]


def _types(values: str) -> str:
    return "".join(f"ALTER TABLE {t} DROP CONSTRAINT {c};"
                   f" ALTER TABLE {t} ADD CONSTRAINT {c} CHECK (type IN ({values}));"
                   for t, c in CHECKS)


def upgrade() -> None:
    op.execute(f"""
    CREATE TABLE comms.portal_invites (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      job_id uuid NOT NULL,
      pipeline_entry_id uuid NOT NULL,
      created_by uuid NOT NULL,
      token_hash bytea NOT NULL UNIQUE,
      expires_at timestamptz NOT NULL,
      revoked_at timestamptz,
      opened_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      -- step 1: confirm details (and consent to the privacy notice)
      ask_details boolean NOT NULL,
      details_at timestamptz,
      consent_version text,
      -- step 2: an assessment elsewhere; the candidate says they've finished
      assessment_name text,
      assessment_url text,
      assessment_at timestamptz,
      -- step 3: pick one of the offered times; it books like any interview
      slot_minutes smallint CHECK (slot_minutes BETWEEN 15 AND 480),
      slot_interviewer_ids uuid[] NOT NULL DEFAULT '{{}}',
      slot_meeting text CHECK (slot_meeting IN ('google_meet', 'teams', 'link', 'in_person',
        'phone')),
      slot_location text,
      slot_notes text,
      interview_id uuid,
      completed_at timestamptz,
      CHECK (ask_details OR assessment_url IS NOT NULL OR slot_minutes IS NOT NULL),
      CHECK ((slot_minutes IS NULL) = (slot_meeting IS NULL)),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id),
      FOREIGN KEY (tenant_id, pipeline_entry_id) REFERENCES workspace.pipeline_entries
        (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, created_by) REFERENCES identity.memberships (tenant_id, user_id),
      FOREIGN KEY (tenant_id, interview_id) REFERENCES comms.interviews (tenant_id, id)
        ON DELETE SET NULL (interview_id)
    );
    -- One live link per candidate and job: sending a new one revokes the old.
    CREATE UNIQUE INDEX ON comms.portal_invites (tenant_id, pipeline_entry_id)
      WHERE revoked_at IS NULL;
    CREATE INDEX ON comms.portal_invites (tenant_id, candidate_id, created_at DESC);
    {tenant_table("comms.portal_invites")}

    CREATE TABLE comms.portal_slots (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      invite_id uuid NOT NULL,
      starts_at timestamptz NOT NULL,
      UNIQUE (tenant_id, id),
      UNIQUE (invite_id, starts_at),
      FOREIGN KEY (tenant_id, invite_id) REFERENCES comms.portal_invites (tenant_id, id)
        ON DELETE CASCADE
    );
    {tenant_table("comms.portal_slots")}

    {_types(NEW)}

    ALTER TABLE bank.candidate_changes DROP CONSTRAINT candidate_changes_source_check,
      ADD CONSTRAINT candidate_changes_source_check
      CHECK (source IN ('excel', 'manual', 'resume', 'portal'));
    """)


def downgrade() -> None:
    op.execute(f"""
    DELETE FROM bank.candidate_changes WHERE source = 'portal';
    ALTER TABLE bank.candidate_changes DROP CONSTRAINT candidate_changes_source_check,
      ADD CONSTRAINT candidate_changes_source_check
      CHECK (source IN ('excel', 'manual', 'resume'));
    DELETE FROM notifications.notifications WHERE type = 'portal_step';
    DELETE FROM notifications.preferences WHERE type = 'portal_step';
    DELETE FROM notifications.tenant_defaults WHERE type = 'portal_step';
    {_types(OLD)}
    DROP TABLE comms.portal_slots;
    DROP TABLE comms.portal_invites;
    """)
