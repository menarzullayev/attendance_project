"""Database writer for AI worker — direct psycopg2 sync access.

Async SQLAlchemy is too heavy for Celery tasks; use sync psycopg2.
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


_conn_lock = threading.Lock()
_shared_conn: psycopg.Connection | None = None


def _get_shared_conn() -> psycopg.Connection:
    """Lazily create / reuse a process-local autocommit connection."""
    global _shared_conn  # noqa: PLW0603
    with _conn_lock:
        if _shared_conn is None or _shared_conn.closed:
            _shared_conn = psycopg.connect(_conninfo(), autocommit=True)
        return _shared_conn


@contextmanager
def _conn() -> Iterator[psycopg.Connection]:
    """Yield the reused connection; on connection failure, drop it so the
    next call reconnects."""
    connection = _get_shared_conn()
    try:
        yield connection
    except psycopg.OperationalError:
        with _conn_lock:
            global _shared_conn  # noqa: PLW0603
            with suppress(Exception):
                connection.close()
            _shared_conn = None
        raise


def search_face(
    embedding_bytes: bytes,
    threshold: float = 0.50,
    top_k: int = 1,
) -> list[dict[str, Any]]:
    """Cosine similarity search via pgvector.

    embedding_bytes: 512-dim float32 (numpy.tobytes()).
    """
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
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(sql, (vec_str, vec_str, top_k))
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]

    matches = []
    for row in rows:
        record = dict(zip(cols, row, strict=True))
        if record["similarity"] >= threshold:
            matches.append(record)
    return matches


def insert_recognition_event(
    user_id: int,
    full_name: str,
    role: str,
    camera_id: int,
    confidence: float,
    snapshot_url: str | None,
) -> UUID:
    """Append immutable recognition event (Event Sourcing)."""
    event_id = uuid4()
    seen_at = datetime.utcnow()
    sql = """
        INSERT INTO recognition_events
            (id, user_id, full_name, role, seen_at, camera_id,
             confidence, snapshot_url, status)
        VALUES
            (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')
    """
    with _conn() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            sql,
            (
                str(event_id),
                user_id,
                full_name,
                role,
                seen_at,
                camera_id,
                confidence,
                snapshot_url,
            ),
        )
        # Also enqueue to sync outbox for shipping to master
        outbox_payload = {
            "event_id": str(event_id),
            "user_id": user_id,
            "seen_at": seen_at.isoformat() + "Z",
            "camera_id": camera_id,
            "confidence": confidence,
            "snapshot_url": snapshot_url,
        }
        cur.execute(
            """
            INSERT INTO sync_outbox (id, event_id, payload, status, retry_count)
            VALUES (%s, %s, %s, 'pending', 0)
            """,
            (str(uuid4()), str(event_id), json.dumps(outbox_payload)),
        )

    logger.bind(event_id=str(event_id), user_id=user_id).info("event saved")
    return event_id


def exists_recent_event(user_id: int, camera_id: int, within_seconds: int = 10) -> bool:
    """Check if user was already recognized within dedupe window."""
    sql = """
        SELECT 1 FROM recognition_events
        WHERE user_id = %s
          AND camera_id = %s
          AND seen_at > (now() at time zone 'utc') - make_interval(secs => %s)
        LIMIT 1
    """
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(sql, (user_id, camera_id, within_seconds))
        return cur.fetchone() is not None


def upsert_user_embedding(user_id: int, embedding_bytes: bytes) -> None:
    """Save embedding to users.embedding."""
    import numpy as np

    arr = np.frombuffer(embedding_bytes, dtype=np.float32)
    vec_str = "[" + ",".join(f"{x:.8f}" for x in arr) + "]"

    sql = "UPDATE users SET embedding = %s::vector WHERE id = %s"
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(sql, (vec_str, user_id))
        if cur.rowcount == 0:
            logger.warning("user not found", user_id=user_id)


def publish_event(event: dict[str, Any]) -> None:
    """Publish realtime event to Redis Pub/Sub."""
    import redis

    r = redis.Redis(
        host=os.getenv("REDIS_HOST", "localhost"),
        port=int(os.getenv("REDIS_PORT", "6379")),
    )
    r.publish("attendance.events", json.dumps(event))
