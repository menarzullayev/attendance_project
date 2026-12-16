"""analysis.db: everything the offline analysis produces, kept apart from the production DB.

Faces are append-only (one row per face found in a processed frame) so their ids
stay stable for the reviewer labels in face_labels. Suspicious cases and clusters
are derived data, rebuilt on every run. Rows older than the snapshot retention are
purged with their crops (decision 0002.B9); report_history keeps only aggregates.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS frames (
    event_id     TEXT PRIMARY KEY,
    day          TEXT NOT NULL,
    seen_at      TEXT NOT NULL,
    camera_id    INTEGER NOT NULL,
    user_id      INTEGER,
    snapshot_rel TEXT,
    n_faces      INTEGER NOT NULL DEFAULT 0,
    error        TEXT,
    processed_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_frames_day ON frames (day);
CREATE TABLE IF NOT EXISTS faces (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id      TEXT NOT NULL REFERENCES frames (event_id) ON DELETE CASCADE,
    idx           INTEGER NOT NULL,
    x INTEGER, y INTEGER, w INTEGER, h INTEGER,
    face_px       INTEGER,
    det_score     REAL,
    frontality    REAL,
    emb           BLOB NOT NULL,
    is_event_face INTEGER NOT NULL DEFAULT 0,
    top1_uid      INTEGER, top1_sim REAL,
    top2_uid      INTEGER, top2_sim REAL,
    event_user_sim REAL,          -- similarity to the user the event was recorded for
    crop_rel      TEXT,
    UNIQUE (event_id, idx)
);
CREATE INDEX IF NOT EXISTS ix_faces_event ON faces (event_id);
CREATE TABLE IF NOT EXISTS face_labels (
    face_id        INTEGER PRIMARY KEY,
    label          TEXT NOT NULL,   -- missed_user | stranger | not_a_face | unsure
    actual_user_id INTEGER,
    reviewer       TEXT NOT NULL,
    note           TEXT,
    labeled_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
-- Reviewer flags on enrolment (reference) photos: wrong person, poor quality... (RPT-6 12.3).
-- Kept here, never in the production DB, like face_labels; never purged.
CREATE TABLE IF NOT EXISTS photo_flags (
    user_id    INTEGER PRIMARY KEY,
    reason     TEXT NOT NULL,   -- wrong_person | poor_quality | duplicate | other
    note       TEXT,
    reviewer   TEXT NOT NULL,
    flagged_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS suspicious (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    kind     TEXT NOT NULL,
    day      TEXT NOT NULL,
    event_id TEXT,
    face_id  INTEGER,
    score    REAL NOT NULL,
    detail   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_susp_kind ON suspicious (kind, score);
CREATE TABLE IF NOT EXISTS clusters (
    face_id    INTEGER PRIMARY KEY,
    cluster_id INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_clusters_cid ON clusters (cluster_id);
CREATE TABLE IF NOT EXISTS cluster_summary (
    cluster_id  INTEGER PRIMARY KEY,
    size        INTEGER NOT NULL,
    n_events    INTEGER NOT NULL,
    n_users     INTEGER NOT NULL,
    top_uid     INTEGER,
    top_share   REAL,
    first_seen  TEXT,
    last_seen   TEXT
);
CREATE TABLE IF NOT EXISTS report_history (day TEXT PRIMARY KEY, report TEXT NOT NULL);
"""


@contextmanager
def connect(path: Path, write: bool = True) -> Iterator[sqlite3.Connection]:
    uri = f"file:{path}" + ("" if write else "?mode=ro")
    conn = sqlite3.connect(uri, uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        if write:
            conn.commit()
    finally:
        conn.close()


def init(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)


def purge_before(conn: sqlite3.Connection, cutoff_day: str, crops_root: Path) -> int:
    """Delete frames (and their faces, labels, crops) older than cutoff_day. Returns frames removed."""
    rows = conn.execute(
        "SELECT f.id, f.crop_rel FROM faces f JOIN frames fr ON fr.event_id = f.event_id"
        " WHERE fr.day < ?",
        (cutoff_day,),
    ).fetchall()
    for r in rows:
        if r["crop_rel"]:
            (crops_root / r["crop_rel"]).unlink(missing_ok=True)
    ids = [r["id"] for r in rows]
    for i in range(0, len(ids), 500):
        chunk = ids[i : i + 500]
        marks = ",".join("?" * len(chunk))
        conn.execute(f"DELETE FROM face_labels WHERE face_id IN ({marks})", chunk)  # nosec B608
    n = conn.execute("DELETE FROM frames WHERE day < ?", (cutoff_day,)).rowcount
    # empty per-day crop folders go too
    for d in crops_root.glob("*"):
        if d.is_dir() and d.name < cutoff_day:
            for sub in sorted(d.rglob("*"), reverse=True):
                if sub.is_dir():
                    sub.rmdir()
            d.rmdir()
    return n
