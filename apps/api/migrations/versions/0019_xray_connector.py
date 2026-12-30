"""The X-ray connector (search API, Brave): a workspace may store its key like the GitHub
token (PRD §9.1, SOURCING_AI_SPEC §4).

Revision ID: 0019
Revises: 0018
"""

from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE connectors.connector_configs
      DROP CONSTRAINT connector_configs_connector_key_check,
      ADD CONSTRAINT connector_configs_connector_key_check
        CHECK (connector_key IN ('github', 'stackexchange', 'orcid', 'xray'));
    """)


def downgrade() -> None:
    op.execute("""
    DELETE FROM connectors.connector_configs WHERE connector_key = 'xray';
    ALTER TABLE connectors.connector_configs
      DROP CONSTRAINT connector_configs_connector_key_check,
      ADD CONSTRAINT connector_configs_connector_key_check
        CHECK (connector_key IN ('github', 'stackexchange', 'orcid'));
    """)
