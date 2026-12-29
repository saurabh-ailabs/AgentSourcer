"""workspace: events, with their jobs, places and business units (PRD §6.2, DATA_MODEL §6.3)

Revision ID: 0008
Revises: 0007
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE workspace.events (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      name text NOT NULL,
      description text,
      type text NOT NULL CHECK (type IN ('hiring_drive', 'campus', 'location', 'project',
        'custom')),
      start_date date,
      end_date date CHECK (end_date >= start_date),
      owner_id uuid NOT NULL,
      team_id uuid,
      default_process_id uuid,
      status text NOT NULL CHECK (status IN ('planned', 'active', 'closed')),
      created_by uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      archived_at timestamptz,
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, owner_id) REFERENCES identity.memberships (tenant_id, user_id),
      FOREIGN KEY (tenant_id, created_by) REFERENCES identity.memberships (tenant_id, user_id),
      FOREIGN KEY (tenant_id, team_id) REFERENCES identity.teams (tenant_id, id),
      FOREIGN KEY (tenant_id, default_process_id) REFERENCES workspace.processes (tenant_id, id)
    );
    CREATE INDEX ON workspace.events (tenant_id, status);
    CREATE INDEX ON workspace.events (tenant_id, owner_id);
    CREATE INDEX ON workspace.events (tenant_id, team_id);

    CREATE TABLE workspace.event_jobs (
      tenant_id uuid NOT NULL,
      event_id uuid NOT NULL,
      job_id uuid NOT NULL,
      position int NOT NULL,
      PRIMARY KEY (event_id, job_id),
      FOREIGN KEY (tenant_id, event_id) REFERENCES workspace.events (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, job_id) REFERENCES workspace.jobs (tenant_id, id) ON DELETE CASCADE
    );
    CREATE INDEX ON workspace.event_jobs (tenant_id, job_id);

    CREATE TABLE workspace.event_locations (
      tenant_id uuid NOT NULL,
      event_id uuid NOT NULL,
      place_id int NOT NULL REFERENCES taxonomy.places,
      position int NOT NULL,
      PRIMARY KEY (event_id, place_id),
      FOREIGN KEY (tenant_id, event_id) REFERENCES workspace.events (tenant_id, id)
        ON DELETE CASCADE
    );

    CREATE TABLE workspace.event_bus (
      tenant_id uuid NOT NULL,
      event_id uuid NOT NULL,
      bu_id uuid NOT NULL,
      PRIMARY KEY (event_id, bu_id),
      FOREIGN KEY (tenant_id, event_id) REFERENCES workspace.events (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, bu_id) REFERENCES identity.business_units (tenant_id, id)
    );
    CREATE INDEX ON workspace.event_bus (tenant_id, bu_id);
    """)
    for table in ("workspace.events", "workspace.event_jobs", "workspace.event_locations",
                  "workspace.event_bus"):
        op.execute(tenant_table(table))


def downgrade() -> None:
    op.execute("""
    DROP TABLE workspace.event_bus, workspace.event_locations, workspace.event_jobs,
      workspace.events;
    """)
