"""Add app_state key-value table for persistent worker state.

Stores opaque key→value pairs for worker bookkeeping (e.g. last enrollment
timestamp) that must survive container restarts without growing the users table.

Revision ID: 20260611_0007
Revises: 20260611_0006
Create Date: 2026-06-11
"""

from __future__ import annotations

from alembic import op

revision = "20260611_0007"
down_revision = "20260611_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS app_state (
            key      TEXT PRIMARY KEY,
            value    TEXT NOT NULL,
            saved_at REAL NOT NULL
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS app_state")
