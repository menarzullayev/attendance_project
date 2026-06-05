"""Sync psycopg DB helpers for AI worker and sync worker.

Runs inside ThreadPoolExecutor — cannot use asyncio/SQLAlchemy async.
"""

from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager, suppress
from datetime import datetime
from typing import Any, Iterator
from uuid import UUID, uuid4

import psycopg
from loguru import logger


def _conninfo() -> str:
    return (
        f"host={os.getenv('DB_HOST', 'localhost')} "
        f"port={os.getenv('DB_PORT', '5432')} "
        f"dbname={os.getenv('DB_NAME', 'sas')} "
        f"user={os.getenv('DB_USER', 'sas_dev')} "
        f"password={os.getenv('DB_PASSWORD', 'devpass')}"
    )


# ─── Shared autocommit connection (AI worker — one thread) ─────────────────

_ai_lock = threading.Lock()
_ai_conn: psycopg.Connection | None = None


def _get_ai_conn() -> psycopg.Connection:
    global _ai_conn  # noqa: PLW0603
    with _ai_lock:
        if _ai_conn is None or _ai_conn.closed:
            _ai_conn = psycopg.connect(_conninfo(), autocommit=True)
        return _ai_conn


@contextmanager
def _ai_db() -> Iterator[psycopg.Connection]:
    connection = _get_ai_conn()
    try:
        yield connection
    except psycopg.OperationalError:
        with _ai_lock:
            global _ai_conn  # noqa: PLW0603
            with suppress(Exception):
                connection.close()
            _ai_conn = None
        raise


# ─── Sync worker uses short-lived connections ───────────────────────────────

@contextmanager
def _sync_db() -> Iterator[psycopg.Connection]:
    with psycopg.connect(_conninfo()) as c:
        yield c


# ─── AI worker operations ───────────────────────────────────────────────────

def search_face(
    embedding_bytes: bytes,
    threshold: float = 0.50,
    top_k: int = 1,
) -> list[dict[str, Any]]:
    import numpy as np

    arr = np.frombuffer(embedding_bytes, dtype=np.float32)
    vec_str = "[" + ",".join(f"{x:.8f}" for x in arr) + "]"

    sql = """
        SELECT
            id AS user_id,
            full_name,
            role,
            group_id,
            1 - (embedding <=> %s::vector) AS similarity
        FROM users
        WHERE embedding IS NOT NULL AND is_active = true
        ORDER BY embedding <=> %s::vector
        LIMIT %s
    """
    with _ai_db() as conn, conn.cursor() as cur:
        cur.execute(sql, (vec_str, vec_str, top_k))
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]

    return [
        record
        for row in rows
        if (record := dict(zip(cols, row, strict=True)))["similarity"] >= threshold
    ]


def insert_recognition_event(
    user_id: int,
    full_name: str,
    role: str,
    camera_id: int,
    confidence: float,
    snapshot_url: str | None,
) -> UUID:
    event_id = uuid4()
    seen_at = datetime.utcnow()
    sql = """
        INSERT INTO recognition_events
            (id, user_id, full_name, role, seen_at, camera_id,
             confidence, snapshot_url, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')
    """
    outbox_sql = """
        INSERT INTO sync_outbox (id, event_id, payload, status, retry_count)
        VALUES (%s, %s, %s, 'pending', 0)
    """
    outbox_payload = json.dumps({
        "event_id": str(event_id),
        "user_id": user_id,
        "seen_at": seen_at.isoformat() + "Z",
        "camera_id": camera_id,
        "confidence": confidence,
        "snapshot_url": snapshot_url,
    })
    with _ai_db() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(sql, (str(event_id), user_id, full_name, role, seen_at,
                          camera_id, confidence, snapshot_url))
        cur.execute(outbox_sql, (str(uuid4()), str(event_id), outbox_payload))

    logger.bind(event_id=str(event_id), user_id=user_id).info("recognition event saved")
    return event_id


def exists_recent_event(user_id: int, camera_id: int, within_seconds: int = 10) -> bool:
    sql = """
        SELECT 1 FROM recognition_events
        WHERE user_id = %s
          AND camera_id = %s
          AND seen_at > (now() at time zone 'utc') - make_interval(secs => %s)
        LIMIT 1
    """
    with _ai_db() as conn, conn.cursor() as cur:
        cur.execute(sql, (user_id, camera_id, within_seconds))
        return cur.fetchone() is not None


def upsert_user_embedding(user_id: int, embedding_bytes: bytes) -> None:
    import numpy as np

    arr = np.frombuffer(embedding_bytes, dtype=np.float32)
    vec_str = "[" + ",".join(f"{x:.8f}" for x in arr) + "]"
    sql = "UPDATE users SET embedding = %s::vector WHERE id = %s"
    with _ai_db() as conn, conn.cursor() as cur:
        cur.execute(sql, (vec_str, user_id))
        if cur.rowcount == 0:
            logger.warning("upsert_embedding: user not found", user_id=user_id)


# ─── Sync worker operations ─────────────────────────────────────────────────

def fetch_pending_outbox(limit: int = 100) -> list[dict]:
    sql = """
        SELECT id, event_id, payload, retry_count
        FROM sync_outbox
        WHERE status = 'pending'
        ORDER BY created_at
        LIMIT %s
    """
    with _sync_db() as c, c.cursor() as cur:
        cur.execute(sql, (limit,))
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row, strict=True)) for row in rows]


def mark_synced(outbox_ids: list[UUID]) -> int:
    if not outbox_ids:
        return 0
    sql = "UPDATE sync_outbox SET status = 'synced', sent_at = NOW() WHERE id = ANY(%s)"
    with _sync_db() as c, c.cursor() as cur:
        cur.execute(sql, ([str(x) for x in outbox_ids],))
        c.commit()
        return cur.rowcount


def mark_failed(outbox_ids: list[UUID], error: str) -> int:
    if not outbox_ids:
        return 0
    sql = """
        UPDATE sync_outbox
        SET retry_count = retry_count + 1,
            last_error = %s,
            status = CASE WHEN retry_count >= 6 THEN 'failed' ELSE 'pending' END
        WHERE id = ANY(%s)
    """
    with _sync_db() as c, c.cursor() as cur:
        cur.execute(sql, (error[:500], [str(x) for x in outbox_ids]))
        c.commit()
        return cur.rowcount


def upsert_user(data: dict) -> None:
    sql = """
        INSERT INTO users
            (id, full_name, role, group_id, department_id, faculty_id,
             photo_url, email, phone, is_active, synced_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
            full_name = EXCLUDED.full_name,
            role = EXCLUDED.role,
            group_id = EXCLUDED.group_id,
            department_id = EXCLUDED.department_id,
            faculty_id = EXCLUDED.faculty_id,
            photo_url = EXCLUDED.photo_url,
            email = EXCLUDED.email,
            phone = EXCLUDED.phone,
            is_active = EXCLUDED.is_active,
            synced_at = EXCLUDED.synced_at
    """
    with _sync_db() as c, c.cursor() as cur:
        cur.execute(sql, (
            data["id"], data.get("full_name", ""), data.get("role", "student"),
            data.get("group_id"), data.get("department_id"), data.get("faculty_id"),
            data.get("photo_url"), data.get("email"), data.get("phone"),
            data.get("is_active", True), datetime.utcnow(),
        ))
        c.commit()
    logger.bind(user_id=data["id"]).info("user upserted")
