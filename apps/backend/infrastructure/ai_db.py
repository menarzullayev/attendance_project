"""Sync sqlite3 DB helpers for AI worker and sync worker.

Runs inside ThreadPoolExecutor — cannot use asyncio/SQLAlchemy async.
Vector search is done in-process with numpy cosine similarity.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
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
            _ai_conn.row_factory = sqlite3.Row
            # Add next_retry_at column if missing (safe: ignored if already exists)
            try:
                _ai_conn.execute(
                    "ALTER TABLE sync_outbox ADD COLUMN next_retry_at TEXT"
                )
                _ai_conn.commit()
            except sqlite3.OperationalError:
                pass  # column already exists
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

_EMBED_DIM = 512  # ArcFace embedding dimension

try:
    import faiss as _faiss  # type: ignore[import-untyped]

    _FAISS_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised only when faiss is absent
    _faiss = None  # type: ignore[assignment]
    _FAISS_AVAILABLE = False

_faiss_lock = threading.Lock()
_faiss_index: Any = None
_faiss_meta: list[dict[str, Any]] = []  # row metadata aligned with index positions
_faiss_dirty: bool = True


def _invalidate_faiss_index() -> None:
    """Mark the FAISS index for rebuild on next search."""
    global _faiss_dirty  # noqa: PLW0603
    with _faiss_lock:
        _faiss_dirty = True


def _load_active_embeddings() -> tuple[list[dict[str, Any]], Any]:
    """Fetch active users with embeddings; return (meta, normalized matrix)."""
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

    global _faiss_index, _faiss_meta, _faiss_dirty  # noqa: PLW0603
    meta, matrix = _load_active_embeddings()
    _faiss_meta = meta

    if _FAISS_AVAILABLE and matrix.shape[0] > 0:
        index = _faiss.IndexFlatIP(_EMBED_DIM)
        index.add(np.ascontiguousarray(matrix))
        _faiss_index = index
    else:
        # Either faiss is unavailable (numpy fallback uses the ndarray) or
        # there are no embeddings yet.
        _faiss_index = matrix  # stored as ndarray for numpy fallback path

    _faiss_dirty = False
    logger.info("FAISS index rebuilt", n=matrix.shape[0])


def _search_numpy(
    query_norm: Any,
    matrix: Any,
    threshold: float,
    top_k: int,
) -> list[dict[str, Any]]:
    """Brute-force cosine search fallback when faiss is unavailable."""
    import numpy as np

    if matrix.shape[0] == 0:
        return []
    sims = matrix @ query_norm  # both L2-normalized → cosine similarity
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
        if _faiss_dirty or _faiss_index is None:
            _rebuild_faiss_index()

        # Numpy fallback: index is stored as an ndarray matrix.
        if not _FAISS_AVAILABLE or not isinstance(_faiss_index, _faiss.Index):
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


def insert_recognition_event(
    user_id: int,
    sammu_user_id: int,
    full_name: str,
    role: str,
    camera_id: int,
    confidence: float,
    snapshot_url: str | None,
) -> tuple[UUID, UUID]:
    """Returns (event_id, outbox_id)."""
    event_id = uuid4()
    seen_at = datetime.now(timezone.utc).isoformat()
    outbox_id = uuid4()

    sql_event = """
        INSERT INTO recognition_events
            (id, user_id, full_name, role, seen_at, camera_id,
             confidence, snapshot_url, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
    """
    outbox_payload = json.dumps({
        "event_id": str(event_id),
        "sammu_user_id": sammu_user_id,
        "user_id": user_id,
        "seen_at": seen_at,
        "camera_id": camera_id,
        "confidence": confidence,
        "snapshot_url": snapshot_url,
    })
    sql_outbox = """
        INSERT INTO sync_outbox (id, event_id, payload, status, retry_count)
        VALUES (?, ?, ?, 'pending', 0)
    """
    with _ai_db() as conn:
        conn.execute(sql_event, (
            str(event_id), user_id, full_name, role, seen_at,
            camera_id, confidence, snapshot_url,
        ))
        conn.execute(sql_outbox, (str(outbox_id), str(event_id), outbox_payload))
        conn.commit()

    logger.bind(event_id=str(event_id), user_id=user_id).info("recognition event saved")
    return event_id, outbox_id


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
    sql = "UPDATE users SET embedding = ? WHERE id = ?"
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


# Exponential backoff schedule (seconds): retry_count → wait before next attempt
_BACKOFF_SECS = [0, 5, 30, 300, 1800, 3600]


def _backoff_seconds(retry_count: int) -> int:
    idx = min(retry_count, len(_BACKOFF_SECS) - 1)
    return _BACKOFF_SECS[idx]


def mark_failed(outbox_ids: list[UUID], error: str) -> int:
    if not outbox_ids:
        return 0
    placeholders = ",".join("?" * len(outbox_ids))
    # next_retry_at computed per-row based on new retry_count after increment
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
            status = CASE WHEN retry_count >= 5 THEN 'failed' ELSE 'pending' END
        WHERE id IN ({placeholders})
    """
    with _sync_db() as c:
        cur = c.execute(sql, [error[:500]] + [str(x) for x in outbox_ids])
        return cur.rowcount


def upsert_user(data: dict) -> None:
    sql = """
        INSERT OR REPLACE INTO users
            (id, sammu_user_id, full_name, role, group_id, department_id, faculty_id,
             photo_url, email, phone, is_active, synced_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
