"""workspace: jobs, with locations, skills, qualifications, members (PRD §6.1, DATA_MODEL §6.2)

Sourcing platforms (job_platforms) come with the connectors module; events with step 2e.

Revision ID: 0007
Revises: 0006
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE workspace.jobs (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      title text NOT NULL,
      title_id uuid REFERENCES taxonomy.titles,
      -- A draft may leave these empty; an open job has them (checked by the API).
      description text,
      exp_min numeric(4,1) CHECK (exp_min >= 0),
      exp_max numeric(4,1) CHECK (exp_max >= exp_min),
      work_mode text CHECK (work_mode IN ('onsite', 'hybrid', 'remote')),
      openings int NOT NULL DEFAULT 1 CHECK (openings BETWEEN 1 AND 10000),
      salary_min numeric(12,2) CHECK (salary_min >= 0),
      salary_max numeric(12,2) CHECK (salary_max >= salary_min),
      salary_currency char(3),
      status text NOT NULL CHECK (status IN ('draft', 'open', 'on_hold', 'closed_filled',
        'closed_cancelled')),
      target_date date,
      bu_id uuid NOT NULL,
      team_id uuid,
      owner_id uuid NOT NULL,
      process_version_id uuid NOT NULL,
      additional_instructions text,
      created_by uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      closed_at timestamptz,
      archived_at timestamptz,
      UNIQUE (tenant_id, id),
      CHECK ((salary_min IS NULL AND salary_max IS NULL) OR salary_currency IS NOT NULL),
      FOREIGN KEY (tenant_id, bu_id) REFERENCES identity.business_units (tenant_id, id),
      FOREIGN KEY (tenant_id, team_id) REFERENCES identity.teams (tenant_id, id),
      FOREIGN KEY (tenant_id, owner_id) REFERENCES identity.memberships (tenant_id, user_id),
      FOREIGN KEY (tenant_id, created_by) REFERENCES identity.memberships (tenant_id, user_id),
      FOREIGN KEY (tenant_id, process_version_id)
        REFERENCES workspace.process_versions (tenant_id, id)
    );
    CREATE INDEX ON workspace.jobs (tenant_id, status);
    CREATE INDEX ON workspace.jobs (tenant_id, owner_id);
    CREATE INDEX ON workspace.jobs (tenant_id, bu_id);
    CREATE INDEX ON workspace.jobs (tenant_id, team_id);
    CREATE INDEX ON workspace.jobs (tenant_id, process_version_id);

    CREATE TABLE workspace.job_locations (
      tenant_id uuid NOT NULL,
      job_id uuid NOT NULL,
      place_id int NOT NULL REFERENCES taxonomy.places,
      position int NOT NULL,
      PRIMARY KEY (job_id, place_id),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE
    );

    CREATE TABLE workspace.job_skills (
      tenant_id uuid NOT NULL,
      job_id uuid NOT NULL,
      skill_id uuid NOT NULL REFERENCES taxonomy.skills,
      importance text NOT NULL CHECK (importance IN ('must', 'nice')),
      position int NOT NULL,
      PRIMARY KEY (job_id, skill_id),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE
    );

    CREATE TABLE workspace.job_qualifications (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      job_id uuid NOT NULL,
      kind text NOT NULL CHECK (kind IN ('education', 'certification')),
      label text NOT NULL,
      position int NOT NULL,
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE
    );
    CREATE INDEX ON workspace.job_qualifications (job_id);

    -- Hiring managers and collaborators; drives the "assigned jobs" data scope.
    CREATE TABLE workspace.job_members (
      tenant_id uuid NOT NULL,
      job_id uuid NOT NULL,
      user_id uuid NOT NULL,
      role text NOT NULL CHECK (role IN ('hiring_manager', 'collaborator')),
      PRIMARY KEY (job_id, user_id),
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, user_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON workspace.job_members (tenant_id, user_id);
    """)
    for table in ("workspace.jobs", "workspace.job_locations", "workspace.job_skills",
                  "workspace.job_qualifications", "workspace.job_members"):
        op.execute(tenant_table(table))


def downgrade() -> None:
    op.execute("""
    DROP TABLE workspace.job_members, workspace.job_qualifications, workspace.job_skills,
      workspace.job_locations, workspace.jobs;
    """)
