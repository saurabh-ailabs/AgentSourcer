"""Which sources suit a job's country and role (PRD §9.3, DATA_MODEL §11): a global default
table (tenant_id NULL) that a workspace may override for a region with rows of its own.

Seeded for the launch regions, India and the US, plus '*' for everywhere else. Job boards
(naukri, indeed, dice) run only with the workspace's own account (PRD §9.1).

Revision ID: 0025
Revises: 0024
"""

from alembic import op
from uuid_utils.compat import uuid7

from migrations.rls import shared_table

revision = "0025"
down_revision = "0024"

# (region, role family or None, connector, position)
DEFAULTS = [
    ("IN", None, "naukri", 1), ("IN", None, "xray", 2),
    ("US", None, "xray", 1), ("US", None, "indeed", 2),
    ("*", None, "xray", 1),
    ("*", "tech", "github", 1), ("*", "tech", "stackexchange", 2),
    ("US", "tech", "dice", 3),
    ("*", "research", "orcid", 1),
]


def upgrade() -> None:
    op.execute("""
    CREATE TABLE connectors.region_connector_map (
      id uuid PRIMARY KEY,
      tenant_id uuid REFERENCES identity.tenants ON DELETE CASCADE,
      region_code text NOT NULL CHECK (region_code = '*' OR region_code ~ '^[A-Z]{2}$'),
      role_family text CHECK (role_family IN ('tech', 'research', 'design')),
      connector_key text NOT NULL,
      position smallint NOT NULL,
      weight real NOT NULL DEFAULT 1
    );
    CREATE UNIQUE INDEX ON connectors.region_connector_map
      (tenant_id, region_code, role_family, connector_key) NULLS NOT DISTINCT;
    """)
    op.execute(shared_table("connectors.region_connector_map"))
    values = ", ".join(
        f"('{uuid7()}', '{r}', {f"'{f}'" if f else 'NULL'}, '{k}', {p})"
        for r, f, k, p in DEFAULTS)
    op.execute("INSERT INTO connectors.region_connector_map (id, region_code, role_family,"
               f" connector_key, position) VALUES {values}")


def downgrade() -> None:
    op.execute("DROP TABLE connectors.region_connector_map")
