"""Job board accounts (Naukri, Indeed, Dice): a workspace may store its account like the
other source keys, ready for when their connectors are built (PRD §9.1).

Revision ID: 0026
Revises: 0025
"""

from alembic import op

revision = "0026"
down_revision = "0025"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE connectors.connector_configs
      DROP CONSTRAINT connector_configs_connector_key_check,
      ADD CONSTRAINT connector_configs_connector_key_check
        CHECK (connector_key IN ('github', 'stackexchange', 'orcid', 'xray',
                                 'naukri', 'indeed', 'dice'));
    """)


def downgrade() -> None:
    op.execute("""
    DELETE FROM connectors.connector_configs WHERE connector_key IN ('naukri', 'indeed', 'dice');
    ALTER TABLE connectors.connector_configs
      DROP CONSTRAINT connector_configs_connector_key_check,
      ADD CONSTRAINT connector_configs_connector_key_check
        CHECK (connector_key IN ('github', 'stackexchange', 'orcid', 'xray'));
    """)
