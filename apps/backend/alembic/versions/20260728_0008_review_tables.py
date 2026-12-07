"""Accuracy-review tables: per-event metrics, candidate shortlist, human verdicts.

Tuning thresholds from review verdicts only works if the values those
thresholds act on were recorded alongside each decision. The pipeline computed
face size, frontality, detection score and the runner-up similarity and then
discarded all of it, so a verdict of "wrong person" could never be traced back
to the conditions that produced it. These tables close that loop.

Kept out of recognition_events on purpose: that table is the operational record
synced to HEMIS, while this is analysis data with a different lifetime.

Revision ID: 20260728_0008
Revises: 20260611_0007
Create Date: 2026-07-28
"""

from __future__ import annotations

from alembic import op

revision = "20260728_0008"
down_revision = "20260611_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS event_metrics (
            event_id          TEXT PRIMARY KEY,
            -- geometry of the face that won the track
            bbox_x            INTEGER,
            bbox_y            INTEGER,
            bbox_w            INTEGER,
            bbox_h            INTEGER,
            face_px           INTEGER,   -- min(w, h): what AI_MIN_FACE_PX gates on
            frontality        REAL,      -- what AI_MIN_FACE_FRONTALITY gates on
            detection_score   REAL,
            -- identity decision
            similarity        REAL,      -- top-1 cosine
            margin            REAL,      -- top-1 minus top-2
            -- track context: separates a sustained match from a one-frame fluke
            track_frames      INTEGER,
            track_seconds     REAL,
            recognized_frames INTEGER,
            sim_min           REAL,
            sim_max           REAL,
            sim_avg           REAL,
            -- frame context: does accuracy fall apart in a crowd or bad light?
            faces_in_frame    INTEGER,
            frame_brightness  REAL,
            -- clean, un-annotated capture for blind review
            snapshot_path     TEXT,
            created_at        TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_em_face_px ON event_metrics (face_px)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_em_similarity ON event_metrics (similarity)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_em_margin ON event_metrics (margin)")

    # Ranked shortlist behind each decision. Rank 1 is the recorded identity;
    # the rest are what a reviewer picks from when the top hit was wrong.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS event_candidates (
            event_id   TEXT NOT NULL,
            rank       INTEGER NOT NULL,
            user_id    INTEGER NOT NULL,
            full_name  TEXT,
            similarity REAL NOT NULL,
            PRIMARY KEY (event_id, rank)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_ec_user ON event_candidates (user_id)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS review_verdicts (
            id             TEXT PRIMARY KEY,
            event_id       TEXT NOT NULL UNIQUE,
            verdict        TEXT NOT NULL,   -- correct | wrong_person | not_a_face | unsure
            actual_user_id INTEGER,         -- set when verdict = wrong_person
            reviewer       TEXT NOT NULL,
            note           TEXT,
            reviewed_at    TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_rv_verdict ON review_verdicts (verdict)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_rv_reviewed_at ON review_verdicts (reviewed_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS review_verdicts")
    op.execute("DROP TABLE IF EXISTS event_candidates")
    op.execute("DROP TABLE IF EXISTS event_metrics")
