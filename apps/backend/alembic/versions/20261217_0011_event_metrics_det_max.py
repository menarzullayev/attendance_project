"""event_metrics.det_max: highest detection score over the visit's track.

Shadow mode of the new-track gate (RPT-6 14.2): a cut on det_max says which recorded visits a
ByteTrack-style new_track_thresh would have lost. The empty tracks it would have avoided are
counted per day in app_state (track_gate:<day>).

Revision ID: 20261217_0011
Revises: 20261217_0010
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op

revision = "20261217_0011"
down_revision = "20261217_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    have = {r[1] for r in op.get_bind().exec_driver_sql("PRAGMA table_info(event_metrics)")}
    if "det_max" not in have:  # SQLite has no ADD COLUMN IF NOT EXISTS
        op.execute("ALTER TABLE event_metrics ADD COLUMN det_max REAL")


def downgrade() -> None:
    op.execute("ALTER TABLE event_metrics DROP COLUMN det_max")
