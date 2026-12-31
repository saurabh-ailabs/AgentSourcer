"""Saved dashboard layouts (PRD §11): a saved view with scope 'dashboard' whose filters hold the
widget list. The owner's own, or shared read-only with a team they're in, like other views.

Revision ID: 0024
Revises: 0023
"""

from alembic import op

revision = "0024"
down_revision = "0023"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE workspace.saved_views DROP CONSTRAINT saved_views_scope_check;
    ALTER TABLE workspace.saved_views ADD CONSTRAINT saved_views_scope_check
      CHECK (scope IN ('job', 'event', 'bank', 'dashboard'))
    """)


def downgrade() -> None:
    op.execute("""
    DELETE FROM workspace.saved_views WHERE scope = 'dashboard';
    ALTER TABLE workspace.saved_views DROP CONSTRAINT saved_views_scope_check;
    ALTER TABLE workspace.saved_views ADD CONSTRAINT saved_views_scope_check
      CHECK (scope IN ('job', 'event', 'bank'))
    """)
