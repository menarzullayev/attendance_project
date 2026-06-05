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
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator
from uuid import UUID, uuid4

from loguru import logger


def _db_path() -> str:
    return os.getenv("DB_PATH", "data/attendance.sqlite3")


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
            # Add missing columns if not present (safe: ignored if already exist)
            for ddl in [
                "ALTER TABLE sync_outbox ADD COLUMN next_retry_at TEXT",
                "ALTER TABLE users ADD COLUMN enrollment_status TEXT DEFAULT 'pending'",
            ]:
                try:
                    _ai_conn.execute(ddl)
                    _ai_conn.commit()
                except sqlite3.OperationalError:
                    pass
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
            except Exception:
                pass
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


# ── In-memory ANN index (FAISS IndexFlatIP, cosine via L2-normalized vectors) ──
#
# ArcFace embeddings are 512-dim float32. We L2-normalize every vector before
# inserting/querying so that inner product (IndexFlatIP) == cosine similarity.
# The index is lazily (re)built on the first search_face() call after any write
# (upsert_user / upsert_user_embedding flips _faiss_dirty). Rebuild + query are
# guarded by _faiss_lock because search runs inside a ThreadPoolExecutor.
# SAS-13: also rebuilt every _FAISS_REBUILD_INTERVAL_S as a TTL backup.

_EMBED_DIM = 512
_FAISS_REBUILD_INTERVAL_S = 300  # 5-minute TTL refresh

try:
    import faiss as _faiss  # type: ignore[import-untyped]

    _FAISS_AVAILABLE = True
except ImportError:  # pragma: no cover
    _faiss = None  # type: ignore[assignment]
    _FAISS_AVAILABLE = False

_faiss_lock = threading.Lock()
_faiss_index: Any = None
_faiss_meta: list[dict[str, Any]] = []
_faiss_dirty: bool = True
_faiss_last_rebuild: float = 0.0


def _invalidate_faiss_index() -> None:
    global _faiss_dirty  # noqa: PLW0603
    with _faiss_lock:
        _faiss_dirty = True


def _needs_rebuild() -> bool:
    return _faiss_dirty or (_time.monotonic() - _faiss_last_rebuild) > _FAISS_REBUILD_INTERVAL_S


def _load_active_embeddings() -> tuple[list[dict[str, Any]], Any]:
    import numpy as np

    sql = """
        SELECT id AS user_id,
               COALESCE(sammu_user_id, id) AS sammu_user_id,
               full_name, role, group_id, embedding
        FROM users
        WHERE embedding IS NOT NULL AND is_active = 1
    """
    with _ai_db() as conn:
        rows = conn.execute(sql).fetchall()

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
        meta.append({
            "user_id": row["user_id"],
            "sammu_user_id": row["sammu_user_id"],
            "full_name": row["full_name"],
            "role": row["role"],
            "group_id": row["group_id"],
        })
        vectors.append(emb)

    if not vectors:
        return meta, np.zeros((0, _EMBED_DIM), dtype=np.float32)

    matrix = np.vstack(vectors).astype(np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True) + 1e-8
    matrix = matrix / norms
    return meta, matrix


def _rebuild_faiss_index() -> None:
    """Rebuild the FAISS index from the DB. Caller must hold _faiss_lock."""
    import numpy as np

    global _faiss_index, _faiss_meta, _faiss_dirty, _faiss_last_rebuild  # noqa: PLW0603
    meta, matrix = _load_active_embeddings()
    _faiss_meta = meta

    if _FAISS_AVAILABLE and matrix.shape[0] > 0:
        index = _faiss.IndexFlatIP(_EMBED_DIM)
        index.add(np.ascontiguousarray(matrix))
        _faiss_index = index
    else:
        _faiss_index = matrix

    _faiss_dirty = False
    _faiss_last_rebuild = _time.monotonic()
    logger.info("FAISS index rebuilt", n=matrix.shape[0])


def _search_numpy(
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
        meta = _faiss_meta[int(idx)]
        results.append({**meta, "similarity": similarity})
        if len(results) >= top_k:
            break
    return results


def search_face(
    embedding_bytes: bytes,
    threshold: float = 0.50,
    top_k: int = 1,
) -> list[dict[str, Any]]:
    import numpy as np

    query = np.frombuffer(embedding_bytes, dtype=np.float32)
    query_norm = (query / (np.linalg.norm(query) + 1e-8)).astype(np.float32)

    with _faiss_lock:
        if _needs_rebuild() or _faiss_index is None:
            _rebuild_faiss_index()

        if not _FAISS_AVAILABLE or not isinstance(_faiss_index, _faiss.Index if _FAISS_AVAILABLE else type(None)):
            matrix = _faiss_index if _faiss_index is not None else np.zeros(
                (0, _EMBED_DIM), dtype=np.float32
            )
            return _search_numpy(query_norm, matrix, threshold, top_k)

        if _faiss_index.ntotal == 0:
            return []

        k = min(top_k, _faiss_index.ntotal)
        scores, indices = _faiss_index.search(
            np.ascontiguousarray(query_norm.reshape(1, -1)), k
        )

    results: list[dict[str, Any]] = []
    for score, idx in zip(scores[0], indices[0], strict=False):
        if idx < 0:
            continue
        similarity = float(score)
        if similarity < threshold:
            continue
        meta = _faiss_meta[int(idx)]
        results.append({**meta, "similarity": similarity})
    return results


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

            conn.execute(sql_event, (
                str(event_id), ev["user_id"], ev["full_name"], ev["role"],
                seen_at, ev["camera_id"], ev["confidence"], ev["snapshot_url"],
            ))

            should_sync = sync_enabled and not ev.get("local_only", False)
            if should_sync:
                outbox_id = uuid4()
                payload = json.dumps({
                    "event_id": str(event_id),
                    "sammu_user_id": ev["sammu_user_id"],
                    "user_id": ev["user_id"],
                    "seen_at": seen_at,
                    "camera_id": ev["camera_id"],
                    "confidence": ev["confidence"],
                    "snapshot_url": ev["snapshot_url"],
                })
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
    seen_at = datetime.now(timezone.utc).isoformat()
    results = insert_recognition_events_batch(
        [{
            "user_id": user_id,
            "sammu_user_id": sammu_user_id,
            "full_name": full_name,
            "role": role,
            "camera_id": camera_id,
            "confidence": confidence,
            "snapshot_url": snapshot_url,
            "local_only": local_only,
        }],
        seen_at,
    )
    return results[0]


def exists_recent_event(user_id: int, camera_id: int, within_seconds: int = 10) -> bool:
    sql = """
        SELECT 1 FROM recognition_events
        WHERE user_id = ?
          AND camera_id = ?
          AND seen_at > datetime('now', ?)
        LIMIT 1
    """
    interval = f"-{within_seconds} seconds"
    with _ai_db() as conn:
        return conn.execute(sql, (user_id, camera_id, interval)).fetchone() is not None


def upsert_user_embedding(user_id: int, embedding_bytes: bytes) -> None:
    sql = "UPDATE users SET embedding = ?, enrollment_status = 'complete' WHERE id = ?"
    with _ai_db() as conn:
        cur = conn.execute(sql, (embedding_bytes, user_id))
        conn.commit()
        if cur.rowcount == 0:
            logger.warning("upsert_embedding: user not found", user_id=user_id)
    _invalidate_faiss_index()


def fetch_pending_outbox(limit: int = 100) -> list[dict]:
    sql = """
        SELECT id, event_id, payload, retry_count
        FROM sync_outbox
        WHERE status = 'pending'
          AND (next_retry_at IS NULL OR next_retry_at <= datetime('now'))
        ORDER BY created_at
        LIMIT ?
    """
    with _sync_db() as c:
        rows = c.execute(sql, (limit,)).fetchall()
    return [dict(row) for row in rows]


def mark_synced(outbox_ids: list[UUID]) -> int:
    if not outbox_ids:
        return 0
    placeholders = ",".join("?" * len(outbox_ids))
    sql = f"UPDATE sync_outbox SET status = 'synced', sent_at = datetime('now') WHERE id IN ({placeholders})"
    with _sync_db() as c:
        cur = c.execute(sql, [str(x) for x in outbox_ids])
        return cur.rowcount


def mark_failed(outbox_ids: list[UUID], error: str) -> int:
    """Mark outbox rows as failed with exponential backoff.

    SAS-07: status never becomes 'failed' — stays 'pending' indefinitely so
    events are not lost even when sammu.uz is down for hours.
    Max interval capped at 1 hour.
    """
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
    """
    with _sync_db() as c:
        cur = c.execute(sql, [error[:500]] + [str(x) for x in outbox_ids])
        return cur.rowcount


def upsert_user(data: dict) -> None:
    sql = """
        INSERT OR REPLACE INTO users
            (id, sammu_user_id, full_name, role, group_id, department_id, faculty_id,
             photo_url, email, phone, is_active, synced_at, enrollment_status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
    """
    sammu_uid = data.get("sammu_user_id") or data["id"]
    with _sync_db() as c:
        c.execute(sql, (
            data["id"], sammu_uid,
            data.get("full_name", ""), data.get("role", "staff"),
            data.get("group_id"), data.get("department_id"), data.get("faculty_id"),
            data.get("photo_url"), data.get("email"), data.get("phone"),
            1 if data.get("is_active", True) else 0,
            datetime.now(timezone.utc).isoformat(),
        ))
    _invalidate_faiss_index()
    logger.bind(user_id=data["id"]).info("user upserted")
