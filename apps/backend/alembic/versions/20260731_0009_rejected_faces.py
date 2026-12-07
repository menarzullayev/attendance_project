"""rejected_faces — the sample needed to measure recall.

Verdicts can only ever judge visits that were recorded, so review data proves
precision and says nothing about the people the gates threw away. This table
holds a random sample of gated faces put through recognition anyway, recording
who each one would have been. Comparing those identities against the visits
actually recorded for the same day is what turns "how many did we miss?" into
a number.

Rows here are diagnostics: no visit is created from them and nothing is synced.

Revision ID: 20260731_0009
Revises: 20260728_0008
Create Date: 2026-07-31
"""

from __future__ import annotations

from alembic import op

revision = "20260731_0009"
down_revision = "20260728_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS rejected_faces (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            seen_at          TEXT    NOT NULL,
            camera_id        INTEGER NOT NULL,
            reason           TEXT    NOT NULL,   -- too_small | not_frontal
            -- why the gate fired
            face_px          INTEGER,
            bbox_x           INTEGER,
            bbox_y           INTEGER,
            bbox_w           INTEGER,
            bbox_h           INTEGER,
            frontality       REAL,
            detection_score  REAL,
            frame_brightness REAL,
            -- who it would have been, had the gate not fired
            matched_user_id  INTEGER,
            matched_name     TEXT,
            similarity       REAL,
            margin           REAL,
            sample_rate      REAL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_rf_seen_at ON rejected_faces (seen_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_rf_reason ON rejected_faces (reason)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_rf_user ON rejected_faces (matched_user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS rejected_faces")
