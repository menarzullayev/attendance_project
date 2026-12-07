"""Unit tests — ai_db.py: FAISS search, wrappers, single-event insert, count errors."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from collections.abc import Iterator
from unittest.mock import patch
from uuid import uuid4

import numpy as np
import pytest


# ── Minimal schema (mirrors test_pipeline_db.py) ──────────────────────────────

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id               INTEGER PRIMARY KEY,
    sammu_user_id    INTEGER,
    full_name        TEXT    NOT NULL DEFAULT '',
    role             TEXT    NOT NULL DEFAULT 'staff',
    group_id         INTEGER,
    department_id    INTEGER,
    faculty_id       INTEGER,
    photo_url        TEXT,
    email            TEXT,
    phone            TEXT,
    embedding        BLOB,
    is_active        INTEGER NOT NULL DEFAULT 1,
    synced_at        TEXT,
    enrollment_status            TEXT NOT NULL DEFAULT 'pending',
    enrollment_failure_reason    TEXT,
    next_retry_at    TEXT
);
CREATE TABLE IF NOT EXISTS recognition_events (
    id           TEXT    PRIMARY KEY,
    user_id      INTEGER,
    full_name    TEXT,
    role         TEXT,
    seen_at      TEXT,
    camera_id    INTEGER,
    confidence   REAL,
    snapshot_url TEXT,
    status       TEXT NOT NULL DEFAULT 'pending',
    synced_at    TEXT
);
CREATE TABLE IF NOT EXISTS sync_outbox (
    id           TEXT    PRIMARY KEY,
    event_id     TEXT,
    payload      TEXT,
    status       TEXT    NOT NULL DEFAULT 'pending',
    retry_count  INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT    DEFAULT (datetime('now')),
    sent_at      TEXT,
    last_error   TEXT,
    next_retry_at TEXT
);
"""


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """Isolated temp DB with full schema, module globals reset."""
    db_file = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(_SCHEMA)
    conn.close()

    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("ENVIRONMENT", "development")

    from config.settings import get_settings

    get_settings.cache_clear()

    import infrastructure.ai_db as ai_db

    if ai_db._ai_conn is not None:
        try:
            ai_db._ai_conn.close()
        except Exception:
            pass
    ai_db._ai_conn = None

    ai_db._faiss_store._index = None
    ai_db._faiss_store._meta = []
    ai_db._faiss_store._dirty = True

    yield db_file

    if ai_db._ai_conn is not None:
        try:
            ai_db._ai_conn.close()
        except Exception:
            pass
    ai_db._ai_conn = None
    get_settings.cache_clear()


def _rand_emb() -> np.ndarray:
    v = np.random.default_rng(42).standard_normal(512).astype(np.float32)
    return v / (np.linalg.norm(v) + 1e-8)


def _insert_user(db_file, uid: int, emb: np.ndarray | None = None) -> None:
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        "INSERT INTO users (id, sammu_user_id, full_name, role, is_active, embedding) "
        "VALUES (?, ?, 'User', 'staff', 1, ?)",
        (uid, uid, emb.tobytes() if emb is not None else None),
    )
    conn.commit()
    conn.close()


# ── FAISS search path ─────────────────────────────────────────────────────────


class TestFaissSearch:
    def test_faiss_rebuild_and_search(self, db) -> None:
        """Cover lines 171-173 (FAISS index build) and 136-152 (FAISS search)."""
        import infrastructure.ai_db as ai_db

        emb = _rand_emb()
        _insert_user(db, uid=1, emb=emb)

        store = ai_db.FAISSStore()
        results = store.search(emb.tobytes(), threshold=0.5, top_k=1)
        assert len(results) > 0
        assert results[0]["user_id"] == 1
        assert results[0]["similarity"] > 0.5

    def test_faiss_search_empty_index_returns_empty(self, db) -> None:
        import infrastructure.ai_db as ai_db

        store = ai_db.FAISSStore()
        emb = _rand_emb()
        results = store.search(emb.tobytes(), threshold=0.5, top_k=1)
        assert results == []

    def test_faiss_search_below_threshold(self, db) -> None:
        import infrastructure.ai_db as ai_db

        rng1 = np.random.default_rng(42)
        rng2 = np.random.default_rng(999)
        v1 = rng1.standard_normal(512).astype(np.float32)
        v2 = rng2.standard_normal(512).astype(np.float32)
        emb1 = v1 / (np.linalg.norm(v1) + 1e-8)
        emb2 = v2 / (np.linalg.norm(v2) + 1e-8)
        _insert_user(db, uid=1, emb=emb1)

        store = ai_db.FAISSStore()
        # Very high threshold — random vectors should not match
        results = store.search(emb2.tobytes(), threshold=0.99, top_k=1)
        assert results == []


# ── Public wrappers ───────────────────────────────────────────────────────────


class TestPublicWrappers:
    def test_fetch_pending_outbox(self, db) -> None:
        from infrastructure.ai_db import fetch_pending_outbox

        results = fetch_pending_outbox(limit=10)
        assert isinstance(results, list)

    def test_mark_synced_empty_list(self, db) -> None:
        from infrastructure.ai_db import mark_synced

        assert mark_synced([]) == 0

    def test_mark_failed_empty_list(self, db) -> None:
        from infrastructure.ai_db import mark_failed

        assert mark_failed([], "error") == 0

    def test_mark_synced_drops_outbox_keeps_event(self, db) -> None:
        from infrastructure.ai_db import mark_synced

        # Insert outbox row manually
        oid = str(uuid4())
        eid = str(uuid4())
        conn = sqlite3.connect(str(db))
        conn.execute(
            "INSERT INTO sync_outbox (id, event_id, status) VALUES (?, ?, 'pending')",
            (oid, eid),
        )
        conn.execute(
            "INSERT INTO recognition_events (id, user_id, full_name, role, camera_id, seen_at, confidence, status) VALUES (?, 1, 'X', 'staff', 1, '2026-01-01', 0.9, 'pending')",
            (eid,),
        )
        conn.commit()
        conn.close()

        from uuid import UUID

        deleted = mark_synced([UUID(oid)])
        assert deleted == 1

        conn = sqlite3.connect(str(db))
        outbox = conn.execute("SELECT 1 FROM sync_outbox WHERE id = ?", (oid,)).fetchone()
        event = conn.execute(
            "SELECT status, synced_at FROM recognition_events WHERE id = ?", (eid,)
        ).fetchone()
        conn.close()
        assert outbox is None
        assert event[0] == "synced"
        assert event[1]

    def test_mark_failed_increments_retry(self, db) -> None:
        from infrastructure.ai_db import mark_failed
        from uuid import UUID

        oid = str(uuid4())
        conn = sqlite3.connect(str(db))
        conn.execute(
            "INSERT INTO sync_outbox (id, event_id, status) VALUES (?, 'eid', 'pending')",
            (oid,),
        )
        conn.commit()
        conn.close()

        count = mark_failed([UUID(oid)], "connection error")
        assert count == 1


# ── insert_recognition_event single wrapper ───────────────────────────────────


class TestInsertRecognitionEvent:
    def test_single_insert(self, db) -> None:
        from infrastructure.ai_db import insert_recognition_event

        _insert_user(db, uid=1)
        event_id, outbox_id = insert_recognition_event(
            user_id=1,
            sammu_user_id=1,
            full_name="Test User",
            role="staff",
            camera_id=1,
            confidence=0.85,
            snapshot_url=None,
        )
        assert event_id is not None


# ── upsert_user_embedding: user not found ─────────────────────────────────────


class TestUpsertUserEmbedding:
    def test_logs_warning_when_user_not_found(self, db) -> None:
        from infrastructure.ai_db import upsert_user_embedding

        emb = _rand_emb()
        # User 9999 doesn't exist — should log warning but not raise
        upsert_user_embedding(9999, emb.tobytes())


# ── mark_enrollment_failed with log=True ──────────────────────────────────────


class TestMarkEnrollmentFailed:
    def test_log_true(self, db) -> None:
        from infrastructure.ai_db import mark_enrollment_failed

        _insert_user(db, uid=1)
        mark_enrollment_failed(1, "photo_404", log=True)


# ── Count functions ───────────────────────────────────────────────────────────


class TestCountFunctions:
    def test_count_outbox_pending_success(self, db) -> None:
        from infrastructure.ai_db import count_outbox_pending

        assert count_outbox_pending() == 0

    def test_count_outbox_pending_exception(self) -> None:
        from infrastructure.ai_db import count_outbox_pending

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("no such table")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert count_outbox_pending() == -1

    def test_count_enrollment_pending_success(self, db) -> None:
        from infrastructure.ai_db import count_enrollment_pending

        assert count_enrollment_pending() >= 0

    def test_count_enrollment_pending_exception(self) -> None:
        from infrastructure.ai_db import count_enrollment_pending

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("fail")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert count_enrollment_pending() == -1

    def test_count_enrollment_failed_success(self, db) -> None:
        from infrastructure.ai_db import count_enrollment_failed

        assert count_enrollment_failed() >= 0

    def test_count_enrollment_failed_exception(self) -> None:
        from infrastructure.ai_db import count_enrollment_failed

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("fail")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert count_enrollment_failed() == -1

    def test_max_event_seen_at_empty(self, db) -> None:
        from infrastructure.ai_db import max_event_seen_at

        result = max_event_seen_at()
        assert result is None

    def test_max_event_seen_at_exception(self) -> None:
        from infrastructure.ai_db import max_event_seen_at

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("fail")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert max_event_seen_at() is None

    def test_is_db_accessible_true(self, db) -> None:
        from infrastructure.ai_db import is_db_accessible

        assert is_db_accessible() is True

    def test_is_db_accessible_false_on_error(self) -> None:
        from infrastructure.ai_db import is_db_accessible

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("fail")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert is_db_accessible() is False

    def test_count_users_total(self, db) -> None:
        from infrastructure.ai_db import count_users_total

        assert count_users_total() == 0

    def test_count_users_total_exception(self) -> None:
        from infrastructure.ai_db import count_users_total

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("fail")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert count_users_total() == -1

    def test_count_users_with_photo(self, db) -> None:
        from infrastructure.ai_db import count_users_with_photo

        assert count_users_with_photo() == 0

    def test_count_users_with_photo_exception(self) -> None:
        from infrastructure.ai_db import count_users_with_photo

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("fail")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert count_users_with_photo() == -1

    def test_count_users_with_embedding(self, db) -> None:
        from infrastructure.ai_db import count_users_with_embedding

        assert count_users_with_embedding() == 0

    def test_count_users_with_embedding_exception(self) -> None:
        from infrastructure.ai_db import count_users_with_embedding

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("fail")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert count_users_with_embedding() == -1

    def test_enrollment_status_breakdown(self, db) -> None:
        from infrastructure.ai_db import enrollment_status_breakdown

        result = enrollment_status_breakdown()
        assert isinstance(result, list)

    def test_enrollment_status_breakdown_exception(self) -> None:
        from infrastructure.ai_db import enrollment_status_breakdown

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("fail")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert enrollment_status_breakdown() == []

    def test_sample_enrolled_users(self, db) -> None:
        from infrastructure.ai_db import sample_enrolled_users

        result = sample_enrolled_users()
        assert isinstance(result, list)

    def test_sample_enrolled_users_exception(self) -> None:
        from infrastructure.ai_db import sample_enrolled_users

        @contextmanager
        def _broken() -> Iterator[sqlite3.Connection]:
            raise sqlite3.OperationalError("fail")
            yield  # type: ignore[misc]

        with patch("infrastructure.ai_db._sync_db", _broken):
            assert sample_enrolled_users() == []


# ── _ai_db OperationalError recovery ──────────────────────────────────────────


class TestAiDbOperationalError:
    def test_resets_connection_on_operational_error(self, db) -> None:
        """Lines 51-59: _ai_db context resets _ai_conn on OperationalError."""
        import infrastructure.ai_db as ai_db

        # Make sure connection exists
        with ai_db._ai_db():
            pass
        assert ai_db._ai_conn is not None

        # Trigger OperationalError inside the _ai_db context
        with pytest.raises(sqlite3.OperationalError):
            with ai_db._ai_db() as conn:
                conn.execute("SELECT * FROM nonexistent_table_xyz_coverage_test")

        # Connection should be reset to None
        assert ai_db._ai_conn is None
