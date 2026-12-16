"""event_metrics: identity-vote columns.

A track's identity is now the person most of its accepted frames named. These
columns keep what the vote looked like, so the change can be measured on live
traffic: how many frames named the winner, how many different people the track
matched, and whom the old first-frame rule would have recorded instead.

Revision ID: 20261217_0010
Revises: 20260731_0009
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op

revision = "20261217_0010"
down_revision = "20260731_0009"
branch_labels = None
depends_on = None

_COLUMNS = (("votes", "INTEGER"), ("vote_users", "INTEGER"), ("first_user_id", "INTEGER"))


def upgrade() -> None:
    have = {r[1] for r in op.get_bind().exec_driver_sql("PRAGMA table_info(event_metrics)")}
    for name, kind in _COLUMNS:
        if name not in have:  # SQLite has no ADD COLUMN IF NOT EXISTS
            op.execute(f"ALTER TABLE event_metrics ADD COLUMN {name} {kind}")


def downgrade() -> None:
    for name, _ in _COLUMNS:
        op.execute(f"ALTER TABLE event_metrics DROP COLUMN {name}")
