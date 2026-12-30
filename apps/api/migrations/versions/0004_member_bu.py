"""people: each member's business unit, for "their business unit" data access

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE identity.memberships
      ADD COLUMN bu_id uuid,
      ADD FOREIGN KEY (tenant_id, bu_id) REFERENCES identity.business_units (tenant_id, id);
    CREATE INDEX memberships_bu ON identity.memberships (tenant_id, bu_id);
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE identity.memberships DROP COLUMN bu_id;")
