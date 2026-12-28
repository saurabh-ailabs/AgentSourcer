"""workspace: recruitment processes, versions, stages, statuses (PRD §6.3, DATA_MODEL §6.1)

Revision ID: 0005
Revises: 0004
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA workspace;
    GRANT USAGE ON SCHEMA workspace TO app;

    CREATE TABLE workspace.processes (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      name text NOT NULL,
      description text,
      visibility text NOT NULL CHECK (visibility IN ('tenant', 'bu', 'team', 'private')),
      bu_id uuid,
      team_id uuid,
      owner_id uuid NOT NULL,
      current_version_id uuid,
      archived_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      -- Shared with a BU or team means that BU or team is set.
      CHECK ((visibility = 'bu') = (bu_id IS NOT NULL)),
      CHECK ((visibility = 'team') = (team_id IS NOT NULL)),
      FOREIGN KEY (tenant_id, bu_id) REFERENCES identity.business_units (tenant_id, id),
      FOREIGN KEY (tenant_id, team_id) REFERENCES identity.teams (tenant_id, id),
      FOREIGN KEY (tenant_id, owner_id) REFERENCES identity.memberships (tenant_id, user_id)
    );

    -- Saving a process creates a new version; jobs will stay on the version they started with.
    CREATE TABLE workspace.process_versions (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      process_id uuid NOT NULL,
      version int NOT NULL,
      created_by uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, id),
      UNIQUE (process_id, version),
      FOREIGN KEY (tenant_id, process_id) REFERENCES workspace.processes (tenant_id, id)
    );
    ALTER TABLE workspace.processes ADD FOREIGN KEY (tenant_id, current_version_id)
      REFERENCES workspace.process_versions (tenant_id, id);

    CREATE TABLE workspace.stages (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      process_version_id uuid NOT NULL,
      name text NOT NULL,
      position int NOT NULL,
      type text NOT NULL CHECK (type IN ('sourced', 'screening', 'assessment', 'interview',
        'offer', 'hired', 'rejected', 'custom')),
      color text NOT NULL CHECK (color IN ('slate', 'indigo', 'teal', 'sky', 'violet', 'pink',
        'orange', 'lime')),
      sla_days int CHECK (sla_days BETWEEN 1 AND 365),
      auto_action jsonb,
      UNIQUE (tenant_id, id),
      UNIQUE (process_version_id, position),
      FOREIGN KEY (tenant_id, process_version_id)
        REFERENCES workspace.process_versions (tenant_id, id)
    );

    CREATE TABLE workspace.statuses (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL,
      stage_id uuid NOT NULL,
      name text NOT NULL,
      position int NOT NULL,
      category text NOT NULL CHECK (category IN ('not_started', 'in_progress', 'completed',
        'failed_dropped')),
      is_default bool NOT NULL DEFAULT false,
      UNIQUE (tenant_id, id),
      UNIQUE (stage_id, position),
      FOREIGN KEY (tenant_id, stage_id) REFERENCES workspace.stages (tenant_id, id)
    );
    CREATE UNIQUE INDEX statuses_one_default ON workspace.statuses (stage_id) WHERE is_default;
    CREATE INDEX ON workspace.processes (tenant_id, archived_at);
    """)
    for table in ("workspace.processes", "workspace.process_versions", "workspace.stages",
                  "workspace.statuses"):
        op.execute(tenant_table(table))


def downgrade() -> None:
    op.execute("DROP SCHEMA workspace CASCADE")
