"""bank: tags on candidates (PRD §6.5, §8.5), for the talent bank's filters and bulk actions.

Revision ID: 0013
Revises: 0012
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE bank.tags (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      name citext NOT NULL CHECK (length(name) BETWEEN 1 AND 40),
      created_by uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (tenant_id, name),
      UNIQUE (tenant_id, id),
      FOREIGN KEY (tenant_id, created_by) REFERENCES identity.memberships (tenant_id, user_id)
    );

    CREATE TABLE bank.candidate_tags (
      tenant_id uuid NOT NULL,
      candidate_id uuid NOT NULL,
      tag_id uuid NOT NULL,
      added_by uuid NOT NULL,
      added_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (candidate_id, tag_id),
      FOREIGN KEY (tenant_id, candidate_id) REFERENCES bank.candidates (tenant_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, tag_id) REFERENCES bank.tags (tenant_id, id) ON DELETE CASCADE,
      FOREIGN KEY (tenant_id, added_by) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON bank.candidate_tags (tenant_id, tag_id);
    """)
    for table in ("bank.tags", "bank.candidate_tags"):
        op.execute(tenant_table(table))


def downgrade() -> None:
    op.execute("DROP TABLE bank.candidate_tags; DROP TABLE bank.tags;")
