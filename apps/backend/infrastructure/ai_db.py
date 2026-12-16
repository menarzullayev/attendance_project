"""Sync sqlite3 DB helpers for AI worker and sync worker.

Runs inside ThreadPoolExecutor — cannot use asyncio/SQLAlchemy async.
Vector search is done in-process with FAISS (numpy fallback).
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time as _time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from loguru import logger


def _db_path() -> str:
    from config.settings import get_settings

    return get_settings().DB_PATH


_ai_lock = threading.Lock()
_ai_conn: sqlite3.Connection | None = None


def _get_ai_conn() -> sqlite3.Connection:
    global _ai_conn  # noqa: PLW0603
    with _ai_lock:
        if _ai_conn is None:
            path = _db_path()
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            _ai_conn = sqlite3.connect(path, check_same_thread=False)
            _ai_conn.execute("PRAGMA journal_mode=WAL")
            # SAS-04: prevent SQLITE_BUSY under concurrent ai_worker + sync_worker writes
            _ai_conn.execute("PRAGMA busy_timeout=5000")
            _ai_conn.row_factory = sqlite3.Row
        return _ai_conn


@contextmanager
def _ai_db() -> Iterator[sqlite3.Connection]:
    conn = _get_ai_conn()
    try:
        yield conn
    except sqlite3.OperationalError:
        with _ai_lock:
            global _ai_conn  # noqa: PLW0603
            try:
                conn.close()
            except Exception:  # pragma: no cover
                pass  # pragma: no cover
            _ai_conn = None
        raise


@contextmanager
def _sync_db() -> Iterator[sqlite3.Connection]:
    path = _db_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.execute("PRAGMA busy_timeout=5000")
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── FAISS vector index ─────────────────────────────────────────────────────────

try:
    import faiss as _faiss

    _FAISS_AVAILABLE = True  # pragma: no cover
except ImportError:
    _faiss = None  # pragma: no cover
    _FAISS_AVAILABLE = False  # pragma: no cover

_EMBED_DIM = 512

# Shared projection so the full-rebuild path and the incremental add path can
# never drift into producing different meta shapes for the same user.
_EMBED_META_SELECT = """
    SELECT id AS user_id,
           COALESCE(sammu_user_id, id) AS sammu_user_id,
           (sammu_user_id IS NOT NULL) AS has_sammu_mapping,
           full_name, role, group_id, embedding
    FROM users
"""


def _meta_from_row(row: Any) -> dict[str, Any]:
    return {
        "user_id": row["user_id"],
        "sammu_user_id": row["sammu_user_id"],
        "has_sammu_mapping": bool(row["has_sammu_mapping"]),
        "full_name": row["full_name"],
        "role": row["role"],
        "group_id": row["group_id"],
    }


# Rebuild is triggered only when embeddings are marked dirty.
# (We previously used a TTL-based refresh; removing it avoids periodic
# unnecessary rebuilds and CPU/GPU churn during active camera streams.)


class FAISSStore:
    """In-memory ANN index backed by FAISS (numpy fallback).

    ArcFace embeddings are 512-dim float32. Vectors are L2-normalised before
    insert/query so that IndexFlatIP inner product == cosine similarity.
    Index is rebuilt lazily after any write or after the TTL expires.
    All operations are guarded by an internal lock (search runs in ThreadPool).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._index: Any = None
        self._meta: list[dict[str, Any]] = []
        self._dirty: bool = True
        self._last_rebuild: float = 0.0

    # ── public API ──────────────────────────────────────────────────────────

    def search(
        self,
        embedding_bytes: bytes,
        threshold: float = 0.50,
        top_k: int = 1,
    ) -> list[dict[str, Any]]:
        import numpy as np

        query = np.frombuffer(embedding_bytes, dtype=np.float32)
        query_norm = (query / (np.linalg.norm(query) + 1e-8)).astype(np.float32)

        with self._lock:
            if self._needs_rebuild() or self._index is None:
                self._rebuild()

            if not _FAISS_AVAILABLE or not isinstance(
                self._index, _faiss.Index if _FAISS_AVAILABLE else type(None)
            ):
                matrix = (
                    self._index
                    if self._index is not None
                    else np.zeros((0, _EMBED_DIM), dtype=np.float32)
                )
                return self._search_numpy(query_norm, matrix, threshold, top_k)

            if self._index.ntotal == 0:  # pragma: no cover
                return []  # pragma: no cover

            k = min(top_k, self._index.ntotal)  # pragma: no cover
            scores, indices = self._index.search(  # pragma: no cover
                np.ascontiguousarray(query_norm.reshape(1, -1)),
                k,  # pragma: no cover
            )  # pragma: no cover

        results: list[dict[str, Any]] = []  # pragma: no cover
        for score, idx in zip(scores[0], indices[0], strict=False):  # pragma: no cover
            if idx < 0:  # pragma: no cover
                continue  # pragma: no cover
            similarity = float(score)  # pragma: no cover
            if similarity < threshold:  # pragma: no cover
                continue  # pragma: no cover
            results.append({**self._meta[int(idx)], "similarity": similarity})  # pragma: no cover
        return results  # pragma: no cover

    def invalidate(self) -> None:
        with self._lock:
            self._dirty = True

    def add_user(self, meta_row: dict[str, Any], embedding_bytes: bytes) -> bool:
        """Append one newly enrolled user to the live index, no full rebuild.

        Enrollment used to invalidate the whole index per user, so the next
        recognition reloaded all embeddings from SQLite under the same lock the
        camera thread searches on — a batch of N enrollments cost N rebuilds and
        stalled recognition each time.

        Returns:
            True  — appended in place.
            False — caller must invalidate() instead (index not built yet, or
                    this user already has a vector that has to be replaced).
        """
        import numpy as np

        vec = np.frombuffer(embedding_bytes, dtype=np.float32)
        if vec.shape[0] != _EMBED_DIM:
            return False
        vec = (vec / (np.linalg.norm(vec) + 1e-8)).astype(np.float32)

        with self._lock:
            if self._dirty or self._index is None:
                return False  # a rebuild is already pending — it will pick this up
            if any(m["user_id"] == meta_row["user_id"] for m in self._meta):
                return False  # replacement, not an append
            if _FAISS_AVAILABLE and isinstance(self._index, _faiss.Index):  # pragma: no cover
                self._index.add(np.ascontiguousarray(vec.reshape(1, -1)))  # pragma: no cover
            else:
                self._index = np.vstack([self._index, vec.reshape(1, -1)]).astype(np.float32)
            self._meta.append(meta_row)
            return True

    # ── private helpers ─────────────────────────────────────────────────────

    def _needs_rebuild(self) -> bool:
        return self._dirty

    def _rebuild(self) -> None:
        """Rebuild the FAISS index from the DB. Caller must hold self._lock."""
        import numpy as np

        meta, matrix = self._load_embeddings()
        self._meta = meta

        if _FAISS_AVAILABLE and matrix.shape[0] > 0:  # pragma: no cover
            index = _faiss.IndexFlatIP(_EMBED_DIM)  # pragma: no cover
            index.add(np.ascontiguousarray(matrix))  # pragma: no cover
            self._index = index  # pragma: no cover
        else:
            self._index = matrix

        self._dirty = False
        self._last_rebuild = _time.monotonic()
        logger.info("FAISS index rebuilt", n=matrix.shape[0])

    def _load_embeddings(self) -> tuple[list[dict[str, Any]], Any]:
        import numpy as np

        with _ai_db() as conn:
            rows = conn.execute(
                f"{_EMBED_META_SELECT} WHERE embedding IS NOT NULL AND is_active = 1"  # nosec B608
            ).fetchall()

        meta: list[dict[str, Any]] = []
        vectors: list[Any] = []
        for row in rows:
            emb = np.frombuffer(row["embedding"], dtype=np.float32)
            if emb.shape[0] != _EMBED_DIM:
                logger.warning(
                    "skipping embedding with unexpected dim",
                    user_id=row["user_id"],
                    dim=int(emb.shape[0]),
                )
                continue
            meta.append(_meta_from_row(row))
            vectors.append(emb)

        if not vectors:
            return meta, np.zeros((0, _EMBED_DIM), dtype=np.float32)

        matrix = np.vstack(vectors).astype(np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True) + 1e-8
        return meta, matrix / norms

    def _search_numpy(
        self,
        query_norm: Any,
        matrix: Any,
        threshold: float,
        top_k: int,
    ) -> list[dict[str, Any]]:
        import numpy as np

        if matrix.shape[0] == 0:
            return []
        sims = matrix @ query_norm
        order = np.argsort(sims)[::-1]
        results: list[dict[str, Any]] = []
        for idx in order:
            similarity = float(sims[idx])
            if similarity < threshold:
                break
            results.append({**self._meta[int(idx)], "similarity": similarity})
            if len(results) >= top_k:
                break
        return results


# module-level singleton — callers use the free functions below
_faiss_store = FAISSStore()


# ── SyncQueue ──────────────────────────────────────────────────────────────────


class SyncQueue:
    """Manages the sync_outbox table: fetch pending rows and update their status.

    SAS-07: failed rows stay 'pending' with exponential backoff so events are
    never lost even when sammu.uz is down for hours.
    CX-001-3: PRAGMA schema-detection removed after migration adds next_retry_at.
    """

    def fetch_pending(self, limit: int = 100) -> list[dict]:
        """Outbox rows the sync worker may retry now.

        A row with next_retry_at set has already had its first attempt made by
        ai_worker and failed, so it is ours. A row with next_retry_at still NULL
        is either being pushed right now by ai_worker — hands off, or we would
        double-post the visit — or it was orphaned by a crash between insert and
        push, which the created_at grace period below distinguishes.
        """
        sql = """
            SELECT id, event_id, payload, retry_count
            FROM sync_outbox
            WHERE status = 'pending'
              AND (
                    (next_retry_at IS NOT NULL AND next_retry_at <= datetime('now'))
                 OR (next_retry_at IS NULL AND created_at <= datetime('now', '-5 minutes'))
              )
            ORDER BY created_at
            LIMIT ?
        """
        with _sync_db() as c:
            rows = c.execute(sql, (limit,)).fetchall()
        return [dict(row) for row in rows]

    def mark_synced(self, outbox_ids: list[UUID]) -> int:
        """Drop the outbox row and keep the event as a local audit record.

        The outbox row is the retry queue, so it goes once delivered. The
        recognition_events row used to be deleted alongside it, which left no
        local trace to reconcile against HEMIS when a write turned out wrong.
        It is now flagged 'synced' instead and aged out by purge_synced_events().
        """
        if not outbox_ids:
            return 0
        str_ids = [str(x) for x in outbox_ids]
        placeholders = ",".join("?" * len(outbox_ids))
        with _sync_db() as c:
            rows = c.execute(
                f"SELECT event_id FROM sync_outbox WHERE id IN ({placeholders})",  # nosec B608
                str_ids,
            ).fetchall()
            event_ids = [r["event_id"] for r in rows]
            cur = c.execute(f"DELETE FROM sync_outbox WHERE id IN ({placeholders})", str_ids)  # nosec B608
            deleted = cur.rowcount
            if event_ids:
                ep = ",".join("?" * len(event_ids))
                c.execute(
                    "UPDATE recognition_events "
                    "SET status = 'synced', synced_at = datetime('now') "
                    f"WHERE id IN ({ep})",  # nosec B608
                    event_ids,
                )
        return deleted

    def mark_failed(self, outbox_ids: list[UUID], error: str) -> int:
        """Increment retry_count and schedule next attempt with exponential backoff."""
        if not outbox_ids:
            return 0
        placeholders = ",".join("?" * len(outbox_ids))
        sql = f"""
            UPDATE sync_outbox
            SET retry_count = retry_count + 1,
                last_error = ?,
                next_retry_at = datetime('now', '+' || CASE
                    WHEN retry_count + 1 = 1 THEN '5'
                    WHEN retry_count + 1 = 2 THEN '30'
                    WHEN retry_count + 1 = 3 THEN '300'
                    WHEN retry_count + 1 = 4 THEN '1800'
                    ELSE '3600'
                END || ' seconds'),
                status = 'pending'
            WHERE id IN ({placeholders})
        """  # nosec B608 — placeholders are "?,?,?" not user data
        with _sync_db() as c:
            cur = c.execute(sql, [error[:500]] + [str(x) for x in outbox_ids])
            return cur.rowcount


# module-level singleton
_sync_queue = SyncQueue()


# ── Public API wrappers (backward-compatible) ─────────────────────────────────


def search_face(
    embedding_bytes: bytes,
    threshold: float = 0.50,
    top_k: int = 1,
) -> list[dict[str, Any]]:
    return _faiss_store.search(embedding_bytes, threshold, top_k)


def _invalidate_faiss_index() -> None:
    _faiss_store.invalidate()


def fetch_pending_outbox(limit: int = 100) -> list[dict]:
    return _sync_queue.fetch_pending(limit)


def mark_synced(outbox_ids: list[UUID]) -> int:
    return _sync_queue.mark_synced(outbox_ids)


def mark_failed(outbox_ids: list[UUID], error: str) -> int:
    return _sync_queue.mark_failed(outbox_ids, error)


def purge_synced_events(retention_days: int) -> int:
    """Delete already-delivered events older than retention_days.

    Events are kept after sync as a local audit trail (see mark_synced); this
    keeps that trail from growing without bound.
    """
    if retention_days <= 0:
        return 0
    sql = """
        DELETE FROM recognition_events
        WHERE status = 'synced'
          AND replace(replace(seen_at, 'T', ' '), 'Z', '') < datetime('now', ?)
    """
    try:
        with _sync_db() as c:
            cur = c.execute(sql, (f"-{int(retention_days)} days",))
            return int(cur.rowcount)
    except Exception:
        logger.exception("purge_synced_events failed")
        return 0


# ── Recognition event insert ───────────────────────────────────────────────────


def insert_recognition_events_batch(
    events: list[dict[str, Any]],
    seen_at: str,
) -> list[tuple[UUID, UUID | None]]:
    """Batch INSERT recognition_events + sync_outbox in one transaction.

    SAS-09: single transaction for burst of expired tracks.
    SAS-05: if MASTER_SYNC_ENABLED=False, skip outbox insert.
    SAS-11: if local_only=True (no real sammu mapping), skip outbox.
    """
    from config.settings import get_settings

    settings = get_settings()
    sync_enabled = settings.MASTER_SYNC_ENABLED

    sql_event = """
        INSERT INTO recognition_events
            (id, user_id, full_name, role, seen_at, camera_id,
             confidence, snapshot_url, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
    """
    sql_outbox = """
        INSERT INTO sync_outbox (id, event_id, payload, status, retry_count)
        VALUES (?, ?, ?, 'pending', 0)
    """

    results: list[tuple[UUID, UUID | None]] = []
    with _ai_db() as conn:
        for ev in events:
            event_id = uuid4()
            outbox_id: UUID | None = None

            conn.execute(
                sql_event,
                (
                    str(event_id),
                    ev["user_id"],
                    ev["full_name"],
                    ev["role"],
                    seen_at,
                    ev["camera_id"],
                    ev["confidence"],
                    ev["snapshot_url"],
                ),
            )

            should_sync = sync_enabled and not ev.get("local_only", False)
            if should_sync:
                outbox_id = uuid4()
                payload = json.dumps(
                    {
                        "event_id": str(event_id),
                        "sammu_user_id": ev["sammu_user_id"],
                        "user_id": ev["user_id"],
                        "seen_at": seen_at,
                        "camera_id": ev["camera_id"],
                        "confidence": ev["confidence"],
                        "snapshot_url": ev["snapshot_url"],
                        "visit_type": ev["camera_id"],  # 1=kirish, 2=chiqish
                    }
                )
                conn.execute(sql_outbox, (str(outbox_id), str(event_id), payload))

            results.append((event_id, outbox_id))
            logger.bind(event_id=str(event_id), user_id=ev["user_id"]).info(
                "recognition event saved"
            )
        conn.commit()

    return results


def insert_recognition_event(
    user_id: int,
    sammu_user_id: int,
    full_name: str,
    role: str,
    camera_id: int,
    confidence: float,
    snapshot_url: str | None,
    local_only: bool = False,
) -> tuple[UUID, UUID | None]:
    """Single-event wrapper around insert_recognition_events_batch."""
    seen_at = datetime.now(UTC).isoformat()
    results = insert_recognition_events_batch(
        [
            {
                "user_id": user_id,
                "sammu_user_id": sammu_user_id,
                "full_name": full_name,
                "role": role,
                "camera_id": camera_id,
                "confidence": confidence,
                "snapshot_url": snapshot_url,
                "local_only": local_only,
            }
        ],
        seen_at,
    )
    return results[0]


_METRIC_COLUMNS = (
    "event_id",
    "bbox_x",
    "bbox_y",
    "bbox_w",
    "bbox_h",
    "face_px",
    "frontality",
    "detection_score",
    "similarity",
    "margin",
    "track_frames",
    "track_seconds",
    "recognized_frames",
    "sim_min",
    "sim_max",
    "sim_avg",
    "faces_in_frame",
    "frame_brightness",
    "snapshot_path",
    "votes",
    "vote_users",
    "first_user_id",
    "det_max",
)


def insert_event_review_data(rows: list[dict[str, Any]]) -> None:
    """Persist per-event quality metrics and the candidate shortlist.

    Written in the same pass as the event itself so a reviewer's verdict can
    later be joined against the exact conditions that produced the decision.
    Failures here must never take down a recorded visit — this is analysis
    data, not the operational record.
    """
    if not rows:
        return
    placeholders = ",".join("?" * len(_METRIC_COLUMNS))
    sql_metrics = (
        f"INSERT OR REPLACE INTO event_metrics ({','.join(_METRIC_COLUMNS)}) "  # nosec B608
        f"VALUES ({placeholders})"
    )
    sql_candidate = (
        "INSERT OR REPLACE INTO event_candidates (event_id, rank, user_id, full_name, similarity)"
        " VALUES (?, ?, ?, ?, ?)"
    )
    try:
        with _ai_db() as conn:
            for row in rows:
                metrics = row["metrics"]
                conn.execute(sql_metrics, tuple(metrics.get(c) for c in _METRIC_COLUMNS))
                for cand in row.get("candidates") or []:
                    conn.execute(
                        sql_candidate,
                        (
                            metrics["event_id"],
                            cand["rank"],
                            cand["user_id"],
                            cand.get("full_name"),
                            cand["similarity"],
                        ),
                    )
            conn.commit()
    except Exception:
        logger.exception("failed to store review metrics")


_REJECTED_COLUMNS = (
    "seen_at",
    "camera_id",
    "reason",
    "face_px",
    "bbox_x",
    "bbox_y",
    "bbox_w",
    "bbox_h",
    "frontality",
    "detection_score",
    "frame_brightness",
    "matched_user_id",
    "matched_name",
    "similarity",
    "margin",
    "sample_rate",
)


def insert_rejected_faces(rows: list[dict[str, Any]]) -> None:
    """Store the sampled gated faces used to estimate recall.

    Diagnostics only — nothing here becomes a visit or reaches HEMIS, and a
    failure must never disturb recognition.
    """
    if not rows:
        return
    placeholders = ",".join("?" * len(_REJECTED_COLUMNS))
    sql = (
        f"INSERT INTO rejected_faces ({','.join(_REJECTED_COLUMNS)}) "  # nosec B608
        f"VALUES ({placeholders})"
    )
    try:
        with _ai_db() as conn:
            conn.executemany(sql, [tuple(r.get(c) for c in _REJECTED_COLUMNS) for r in rows])
            conn.commit()
    except Exception:
        logger.exception("failed to store rejected-face sample")


def exists_recent_event(user_id: int, camera_id: int, within_seconds: int = 10) -> bool:
    """True when this user was already recorded on this camera very recently.

    seen_at is stored ISO-8601 ("2026-07-28T05:00:00Z") but datetime('now')
    yields "2026-07-28 05:00:00". SQLite compares those as plain text, and 'T'
    (0x54) sorts above ' ' (0x20) — so *every* event from the same day used to
    look "recent" and silently capped each user at one visit per day. Normalise
    both sides to the same shape before comparing.
    """
    sql = """
        SELECT 1 FROM recognition_events
        WHERE user_id = ?
          AND camera_id = ?
          AND replace(replace(seen_at, 'T', ' '), 'Z', '') > datetime('now', ?)
        LIMIT 1
    """
    interval = f"-{within_seconds} seconds"
    with _ai_db() as conn:
        return conn.execute(sql, (user_id, camera_id, interval)).fetchone() is not None


def upsert_user_embedding(user_id: int, embedding_bytes: bytes) -> None:
    sql = """
        UPDATE users
        SET embedding = ?, enrollment_status = 'complete', enrollment_failure_reason = NULL
        WHERE id = ?
    """
    with _ai_db() as conn:
        cur = conn.execute(sql, (embedding_bytes, user_id))
        conn.commit()
        if cur.rowcount == 0:
            logger.warning("upsert_embedding: user not found", user_id=user_id)
            return
        row = conn.execute(
            f"{_EMBED_META_SELECT} WHERE id = ? AND is_active = 1",  # nosec B608
            (user_id,),
        ).fetchone()

    # Append to the live index when possible; only fall back to a full rebuild
    # for replacements or when no index has been built yet.
    if row is None or not _faiss_store.add_user(_meta_from_row(row), embedding_bytes):
        _invalidate_faiss_index()


def get_user_embedding(user_id: int) -> bytes | None:
    with _sync_db() as c:
        row = c.execute("SELECT embedding FROM users WHERE id = ?", (user_id,)).fetchone()
    return bytes(row[0]) if row and row[0] is not None else None


def get_user_enrollment_state(user_id: int) -> dict[str, Any] | None:
    sql = """
        SELECT enrollment_status, enrollment_failure_reason, photo_url,
               CASE WHEN embedding IS NOT NULL THEN 1 ELSE 0 END AS has_embedding
        FROM users WHERE id = ?
    """
    with _sync_db() as c:
        row = c.execute(sql, (user_id,)).fetchone()
    return dict(row) if row else None


def mark_enrollment_failed(
    user_id: int,
    reason: str,
    *,
    log: bool = True,
) -> None:
    sql = """
        UPDATE users
        SET enrollment_status = 'failed', enrollment_failure_reason = ?
        WHERE id = ?
    """
    with _ai_db() as conn:
        conn.execute(sql, (reason[:64], user_id))
        conn.commit()
    if log:
        logger.bind(user_id=user_id, reason=reason).info("enrollment marked failed")


def mark_enrollment_no_photo(user_id: int, reason: str) -> None:
    """User has no usable photo — expected data-quality gap, not a system error."""
    sql = """
        UPDATE users
        SET enrollment_status = 'no_photo', enrollment_failure_reason = ?
        WHERE id = ?
    """
    with _ai_db() as conn:
        conn.execute(sql, (reason[:64], user_id))
        conn.commit()


def count_outbox_pending() -> int:
    try:
        with _sync_db() as c:
            row = c.execute("SELECT COUNT(*) FROM sync_outbox WHERE status = 'pending'").fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return -1


def count_enrollment_pending() -> int:
    try:
        with _sync_db() as c:
            row = c.execute(
                "SELECT COUNT(*) FROM users WHERE enrollment_status = 'pending' AND is_active = 1"
            ).fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return -1


def count_enrollment_failed() -> int:
    try:
        with _sync_db() as c:
            row = c.execute(
                "SELECT COUNT(*) FROM users WHERE enrollment_status = 'failed' AND is_active = 1"
            ).fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return -1


def count_enrollment_no_photo() -> int:
    try:
        with _sync_db() as c:
            row = c.execute(
                "SELECT COUNT(*) FROM users WHERE enrollment_status = 'no_photo' AND is_active = 1"
            ).fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return -1


def max_event_seen_at() -> str | None:
    try:
        with _sync_db() as c:
            row = c.execute("SELECT MAX(seen_at) FROM recognition_events").fetchone()
        return row[0] if row and row[0] else None
    except Exception:
        return None


def is_db_accessible() -> bool:
    return count_outbox_pending() >= 0


def count_users_total() -> int:
    try:
        with _sync_db() as c:
            row = c.execute("SELECT COUNT(*) FROM users").fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return -1


def count_users_with_photo() -> int:
    try:
        with _sync_db() as c:
            row = c.execute(
                "SELECT COUNT(*) FROM users WHERE photo_url IS NOT NULL AND photo_url != ''"
            ).fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return -1


def count_users_with_embedding() -> int:
    try:
        with _sync_db() as c:
            row = c.execute("SELECT COUNT(*) FROM users WHERE embedding IS NOT NULL").fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return -1


def enrollment_status_breakdown() -> list[tuple[str | None, int]]:
    try:
        with _sync_db() as c:
            rows = c.execute(
                "SELECT enrollment_status, COUNT(*) AS n FROM users GROUP BY enrollment_status"
            ).fetchall()
        return [(row[0], int(row[1])) for row in rows]
    except Exception:
        return []


def sample_enrolled_users(limit: int = 5) -> list[dict[str, Any]]:
    sql = """
        SELECT id, full_name, enrollment_status,
               CASE WHEN photo_url IS NOT NULL AND photo_url != '' THEN 1 ELSE 0 END AS has_url,
               length(embedding) AS emb_bytes
        FROM users
        WHERE embedding IS NOT NULL
        ORDER BY id
        LIMIT ?
    """
    try:
        with _sync_db() as c:
            rows = c.execute(sql, (limit,)).fetchall()
        return [dict(row) for row in rows]
    except Exception:
        return []


# ── App state (key-value) ──────────────────────────────────────────────────────


def get_app_state(key: str) -> str | None:
    try:
        with _sync_db() as c:
            row = c.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
        return str(row[0]) if row else None
    except Exception:
        return None


def set_app_state(key: str, value: str) -> None:
    try:
        with _sync_db() as c:
            c.execute(
                "INSERT INTO app_state (key, value, saved_at) VALUES (?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value, saved_at = excluded.saved_at",
                (key, value, _time.time()),
            )
    except Exception:
        pass


def list_app_state(prefix: str) -> list[tuple[str, str]]:
    """(key, value) for every key starting with prefix (prefix compared literally, not as a LIKE)."""
    try:
        with _sync_db() as c:
            rows = c.execute(
                "SELECT key, value FROM app_state WHERE substr(key, 1, ?) = ? ORDER BY key",
                (len(prefix), prefix),
            ).fetchall()
        return [(str(r[0]), str(r[1])) for r in rows]
    except Exception:
        return []


def delete_app_state(key: str) -> None:
    try:
        with _sync_db() as c:
            c.execute("DELETE FROM app_state WHERE key = ?", (key,))
    except Exception:
        pass


# ── Telegram bot reports (read-only) ───────────────────────────────────────────


def events_summary(start: str, end: str) -> dict[str, Any]:
    """Visits recorded in [start, end) (ISO 'YYYY-MM-DDTHH:MM:SSZ', as recognition_events stores them)."""
    with _sync_db() as c:
        row = c.execute(
            "SELECT COUNT(*), COUNT(DISTINCT user_id), MIN(seen_at), MAX(seen_at)"
            " FROM recognition_events WHERE seen_at >= ? AND seen_at < ?",
            (start, end),
        ).fetchone()
        roles = c.execute(
            "SELECT role, COUNT(DISTINCT user_id) FROM recognition_events"
            " WHERE seen_at >= ? AND seen_at < ? GROUP BY role ORDER BY 2 DESC",
            (start, end),
        ).fetchall()
    return {
        "visits": int(row[0]),
        "people": int(row[1]),
        "first": row[2],
        "last": row[3],
        "roles": {str(r[0]): int(r[1]) for r in roles},
    }


def vote_overrides(start: str, end: str) -> list[dict[str, Any]]:
    """Visits where the frame vote picked someone other than the first accepted frame did."""
    with _sync_db() as c:
        rows = c.execute(
            "SELECT e.seen_at, e.full_name AS winner, u.full_name AS first, m.votes, m.vote_users"
            " FROM event_metrics m JOIN recognition_events e ON e.id = m.event_id"
            " LEFT JOIN users u ON u.id = m.first_user_id"
            " WHERE e.seen_at >= ? AND e.seen_at < ?"
            " AND m.first_user_id IS NOT NULL AND m.first_user_id != e.user_id"
            " ORDER BY e.seen_at",
            (start, end),
        ).fetchall()
    return [dict(r) for r in rows]


def visit_det_max(start: str, end: str) -> list[float]:
    """det_max of every visit in [start, end) that has one (new-track gate shadow mode)."""
    with _sync_db() as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(event_metrics)")}
        if "det_max" not in cols:
            return []
        rows = c.execute(
            "SELECT m.det_max FROM event_metrics m JOIN recognition_events e ON e.id = m.event_id"
            " WHERE e.seen_at >= ? AND e.seen_at < ? AND m.det_max IS NOT NULL",
            (start, end),
        ).fetchall()
    return [float(r[0]) for r in rows]


def last_event_at() -> str | None:
    with _sync_db() as c:
        row = c.execute("SELECT MAX(seen_at) FROM recognition_events").fetchone()
    return str(row[0]) if row and row[0] else None


def user_names(ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    with _sync_db() as c:
        rows = c.execute(
            f"SELECT id, full_name FROM users WHERE id IN ({marks})",  # nosec B608 - placeholders only
            ids,
        ).fetchall()
    return {int(r[0]): str(r[1]) for r in rows}


def reviewed_event_ids() -> set[str]:
    with _sync_db() as c:
        rows = c.execute("SELECT event_id FROM review_verdicts").fetchall()
    return {str(r[0]) for r in rows}


def upsert_user(data: dict) -> None:
    """Upsert Yii2 metadata without wiping existing embedding/status."""
    sql = """
        INSERT INTO users
            (id, sammu_user_id, full_name, role, group_id, department_id, faculty_id,
             photo_url, email, phone, is_active, synced_at, enrollment_status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
        ON CONFLICT(id) DO UPDATE SET
            sammu_user_id = excluded.sammu_user_id,
            full_name = excluded.full_name,
            role = excluded.role,
            group_id = excluded.group_id,
            department_id = excluded.department_id,
            faculty_id = excluded.faculty_id,
            photo_url = excluded.photo_url,
            email = excluded.email,
            phone = excluded.phone,
            is_active = excluded.is_active,
            synced_at = excluded.synced_at,
            enrollment_status = CASE
                WHEN users.enrollment_status = 'complete' THEN 'complete'
                WHEN users.enrollment_status IN ('failed', 'no_photo')
                     AND excluded.photo_url IS users.photo_url
                     THEN users.enrollment_status
                WHEN users.enrollment_status IN ('failed', 'no_photo')
                     AND excluded.photo_url != users.photo_url THEN 'pending'
                ELSE users.enrollment_status
            END,
            enrollment_failure_reason = CASE
                WHEN users.enrollment_status = 'complete' THEN NULL
                WHEN users.enrollment_status IN ('failed', 'no_photo')
                     AND excluded.photo_url IS users.photo_url
                     THEN users.enrollment_failure_reason
                ELSE NULL
            END
    """
    sammu_uid = data.get("sammu_user_id") or data["id"]
    with _sync_db() as c:
        c.execute(
            sql,
            (
                data["id"],
                sammu_uid,
                data.get("full_name", ""),
                data.get("role", "staff"),
                data.get("group_id"),
                data.get("department_id"),
                data.get("faculty_id"),
                data.get("photo_url"),
                data.get("email"),
                data.get("phone"),
                1 if data.get("is_active", True) else 0,
                datetime.now(UTC).isoformat(),
            ),
        )
