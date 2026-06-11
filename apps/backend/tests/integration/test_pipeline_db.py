"""Pipeline integration tests — real SQLite, no GPU or ONNX models required.

FAISS is not installed in CI → FAISSStore's numpy fallback is exercised.
FacePipeline is mocked so these tests run without CUDA.

Coverage:
  - FAISSStore: exact match, threshold, wrong dim, rebuild lifecycle
  - SyncQueue: fetch/mark_synced/mark_failed with exponential backoff
  - insert_recognition_events_batch: visit_type propagation (IN/OUT instances),
      local_only, MASTER_SYNC_ENABLED=False
  - exists_recent_event: deduplication window
  - _process_frame end-to-end: full recognition cycle (confirm → expire → DB insert)
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from uuid import UUID, uuid4

import numpy as np
import pytest

# ── Minimal schema — mirrors Alembic migrations ────────────────────────────────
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
    enrollment_failure_reason    TEXT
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
    status       TEXT NOT NULL DEFAULT 'pending'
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


# ── Helpers ────────────────────────────────────────────────────────────────────


def _rand_emb() -> np.ndarray:
    """Random 512-dim L2-normalised float32 vector (simulates ArcFace output)."""
    v = np.random.default_rng().standard_normal(512).astype(np.float32)
    return v / (np.linalg.norm(v) + 1e-8)


def _insert_user(
    db_file: Any,
    user_id: int,
    full_name: str = "Test User",
    embedding: np.ndarray | None = None,
    sammu_user_id: int | None = None,
) -> None:
    sid = sammu_user_id if sammu_user_id is not None else user_id
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        "INSERT INTO users (id, sammu_user_id, full_name, role, is_active, embedding) "
        "VALUES (?, ?, ?, 'staff', 1, ?)",
        (user_id, sid, full_name, embedding.tobytes() if embedding is not None else None),
    )
    conn.commit()
    conn.close()


# ── Fixture: isolated temp DB + reset module globals ──────────────────────────


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    """Fresh SQLite at tmp_path with schema applied.

    Resets ai_db module-level connection + FAISS store so each test is isolated.
    """
    db_file = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(_SCHEMA)
    conn.close()

    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("ENVIRONMENT", "development")

    from config.settings import get_settings

    get_settings.cache_clear()

    import infrastructure.ai_db as ai_db

    # Close any lingering connection from previous tests
    if ai_db._ai_conn is not None:
        try:
            ai_db._ai_conn.close()
        except Exception:
            pass
        ai_db._ai_conn = None

    ai_db._faiss_store.invalidate()

    yield db_file

    # Teardown
    if ai_db._ai_conn is not None:
        try:
            ai_db._ai_conn.close()
        except Exception:
            pass
        ai_db._ai_conn = None

    get_settings.cache_clear()


# ── FAISSStore ─────────────────────────────────────────────────────────────────


class TestFAISSStore:
    def test_empty_db_returns_empty(self, temp_db) -> None:
        from infrastructure.ai_db import _faiss_store

        result = _faiss_store.search(_rand_emb().tobytes(), threshold=0.4, top_k=1)
        assert result == []

    def test_exact_embedding_returns_high_similarity(self, temp_db) -> None:
        emb = _rand_emb()
        _insert_user(temp_db, 1, "Ali Vali", emb)

        import infrastructure.ai_db as ai_db

        ai_db._faiss_store.invalidate()

        results = ai_db._faiss_store.search(emb.tobytes(), threshold=0.8, top_k=1)
        assert len(results) == 1
        assert results[0]["user_id"] == 1
        assert results[0]["full_name"] == "Ali Vali"
        assert results[0]["similarity"] > 0.99

    def test_orthogonal_query_below_threshold(self, temp_db) -> None:
        """A vector with low cosine similarity to stored ones → no match."""
        emb_stored = _rand_emb()
        _insert_user(temp_db, 1, "Known User", emb_stored)

        import infrastructure.ai_db as ai_db

        ai_db._faiss_store.invalidate()

        # Independent random vector: expected cos_sim ≈ 0 for high-dim space
        emb_query = _rand_emb()
        # Use a high threshold so only the exact match (similarity=1.0) would pass
        results = ai_db._faiss_store.search(emb_query.tobytes(), threshold=0.95, top_k=1)
        assert results == []

    def test_wrong_dim_embedding_silently_skipped(self, temp_db) -> None:
        """User with 256-dim (wrong) embedding must be excluded — no crash."""
        bad_emb = np.random.default_rng().standard_normal(256).astype(np.float32)
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, embedding) "
            "VALUES (1, 'Bad User', 'staff', 1, ?)",
            (bad_emb.tobytes(),),
        )
        conn.commit()
        conn.close()

        import infrastructure.ai_db as ai_db

        ai_db._faiss_store.invalidate()

        results = ai_db._faiss_store.search(_rand_emb().tobytes(), threshold=0.0, top_k=5)
        assert results == []

    def test_multiple_users_top_k_respected(self, temp_db) -> None:
        embs = [_rand_emb() for _ in range(5)]
        for i, e in enumerate(embs):
            _insert_user(temp_db, i + 1, f"User {i + 1}", e)

        import infrastructure.ai_db as ai_db

        ai_db._faiss_store.invalidate()

        # Query with exact copy of embs[0] → it must be ranked first
        results = ai_db._faiss_store.search(embs[0].tobytes(), threshold=0.0, top_k=2)
        assert len(results) == 2
        assert results[0]["user_id"] == 1
        assert results[0]["similarity"] > 0.99

    def test_inactive_user_excluded(self, temp_db) -> None:
        """Users with is_active=0 must not appear in FAISS search."""
        emb = _rand_emb()
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, embedding) "
            "VALUES (1, 'Inactive', 'staff', 0, ?)",
            (emb.tobytes(),),
        )
        conn.commit()
        conn.close()

        import infrastructure.ai_db as ai_db

        ai_db._faiss_store.invalidate()

        results = ai_db._faiss_store.search(emb.tobytes(), threshold=0.5, top_k=1)
        assert results == []


# ── SyncQueue ──────────────────────────────────────────────────────────────────


class TestSyncQueue:
    def _insert_row(self, db_file: Any, row_id: str, retry_count: int = 0) -> None:
        conn = sqlite3.connect(str(db_file))
        conn.execute(
            "INSERT INTO sync_outbox (id, event_id, payload, status, retry_count) "
            "VALUES (?, ?, '{}', 'pending', ?)",
            (row_id, str(uuid4()), retry_count),
        )
        conn.commit()
        conn.close()

    def test_fetch_pending_returns_ready_rows(self, temp_db) -> None:
        row_id = str(uuid4())
        self._insert_row(temp_db, row_id)

        from infrastructure.ai_db import _sync_queue

        rows = _sync_queue.fetch_pending(limit=10)
        assert len(rows) == 1
        assert rows[0]["id"] == row_id
        assert rows[0]["retry_count"] == 0

    def test_mark_synced_removes_from_pending(self, temp_db) -> None:
        row_id = str(uuid4())
        self._insert_row(temp_db, row_id)

        from infrastructure.ai_db import _sync_queue

        updated = _sync_queue.mark_synced([UUID(row_id)])
        assert updated == 1

        rows = _sync_queue.fetch_pending()
        assert rows == []

    def test_first_failure_increments_retry_count(self, temp_db) -> None:
        row_id = str(uuid4())
        self._insert_row(temp_db, row_id)

        from infrastructure.ai_db import _sync_queue

        _sync_queue.mark_failed([UUID(row_id)], "connection refused")

        conn = sqlite3.connect(str(temp_db))
        row = conn.execute(
            "SELECT retry_count, next_retry_at FROM sync_outbox WHERE id=?", (row_id,)
        ).fetchone()
        conn.close()

        assert row[0] == 1
        assert row[1] is not None  # backoff scheduled

    def test_fourth_failure_uses_1800s_backoff(self, temp_db) -> None:
        """After the 4th failure the backoff should be 1800s (30 minutes)."""
        row_id = str(uuid4())
        self._insert_row(temp_db, row_id)

        from infrastructure.ai_db import _sync_queue

        for i in range(4):
            _sync_queue.mark_failed([UUID(row_id)], f"err {i}")

        conn = sqlite3.connect(str(temp_db))
        row = conn.execute(
            "SELECT retry_count, next_retry_at FROM sync_outbox WHERE id=?", (row_id,)
        ).fetchone()
        conn.close()

        assert row[0] == 4

        # next_retry_at should be about 1800s from now — verify it's at least 20 min out
        import datetime

        next_retry = datetime.datetime.strptime(row[1], "%Y-%m-%d %H:%M:%S")
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        delta_s = (next_retry - now).total_seconds()
        assert delta_s > 60 * 20, f"Expected >1200s backoff, got {delta_s:.0f}s"

    def test_fetch_skips_rows_with_future_next_retry_at(self, temp_db) -> None:
        """Rows not yet due for retry must not be returned by fetch_pending."""
        row_id = str(uuid4())
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO sync_outbox (id, event_id, payload, status, retry_count, next_retry_at) "
            "VALUES (?, ?, '{}', 'pending', 1, datetime('now', '+1 hour'))",
            (row_id, str(uuid4())),
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import _sync_queue

        rows = _sync_queue.fetch_pending()
        assert rows == []

    def test_null_next_retry_at_is_immediately_fetchable(self, temp_db) -> None:
        """A row with next_retry_at IS NULL is always due."""
        row_id = str(uuid4())
        self._insert_row(temp_db, row_id)  # next_retry_at = NULL

        from infrastructure.ai_db import _sync_queue

        rows = _sync_queue.fetch_pending()
        assert len(rows) == 1


# ── insert_recognition_events_batch ───────────────────────────────────────────


class TestInsertRecognitionEventsBatch:
    def _ev(self, user_id: int = 1, local_only: bool = False, **kw: Any) -> dict[str, Any]:
        return {
            "user_id": user_id,
            "sammu_user_id": user_id + 500,  # different → local_only=False
            "full_name": "Test User",
            "role": "staff",
            "camera_id": 1,
            "confidence": 0.88,
            "snapshot_url": None,
            "local_only": local_only,
            **kw,
        }

    def test_visit_type_1_for_in_instance(self, temp_db, monkeypatch) -> None:
        """Entrance instance (SYNC_DEFAULT_VISIT_TYPE=1) → outbox payload visit_type=1."""
        monkeypatch.setenv("SYNC_DEFAULT_VISIT_TYPE", "1")
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        from config.settings import get_settings

        get_settings.cache_clear()

        from infrastructure.ai_db import insert_recognition_events_batch

        insert_recognition_events_batch([self._ev()], "2026-06-08T10:00:00Z")

        conn = sqlite3.connect(str(temp_db))
        row = conn.execute("SELECT payload FROM sync_outbox LIMIT 1").fetchone()
        conn.close()

        assert row is not None
        assert json.loads(row[0])["visit_type"] == 1

    def test_visit_type_2_for_out_instance(self, temp_db, monkeypatch) -> None:
        """Exit instance (SYNC_DEFAULT_VISIT_TYPE=2) → outbox payload visit_type=2.

        This directly tests the critical fix: before the fix ai_worker.py was
        hardcoded to visit_type=1, so the OUT instance would write wrong data
        to sammu.uz tb_user_visit.type column (1=kirdi/2=chiqdi).
        """
        monkeypatch.setenv("SYNC_DEFAULT_VISIT_TYPE", "2")
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        from config.settings import get_settings

        get_settings.cache_clear()

        from infrastructure.ai_db import insert_recognition_events_batch

        insert_recognition_events_batch([self._ev()], "2026-06-08T10:00:00Z")

        conn = sqlite3.connect(str(temp_db))
        row = conn.execute("SELECT payload FROM sync_outbox LIMIT 1").fetchone()
        conn.close()

        assert row is not None, "sync_outbox row missing — outbox not created"
        payload = json.loads(row[0])
        assert payload["visit_type"] == 2, (
            f"EXIT instance must write visit_type=2 to sammu.uz; got {payload.get('visit_type')}"
        )

    def test_local_only_skips_outbox(self, temp_db, monkeypatch) -> None:
        """local_only=True means sammu_user_id==user_id (no real sammu mapping).
        recognition_events is created but sync_outbox must be skipped."""
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        from config.settings import get_settings

        get_settings.cache_clear()

        from infrastructure.ai_db import insert_recognition_events_batch

        insert_recognition_events_batch([self._ev(local_only=True)], "2026-06-08T10:00:00Z")

        conn = sqlite3.connect(str(temp_db))
        re_count = conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0]
        out_count = conn.execute("SELECT COUNT(*) FROM sync_outbox").fetchone()[0]
        conn.close()

        assert re_count == 1
        assert out_count == 0

    def test_master_sync_disabled_no_outbox(self, temp_db, monkeypatch) -> None:
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "false")
        from config.settings import get_settings

        get_settings.cache_clear()

        from infrastructure.ai_db import insert_recognition_events_batch

        insert_recognition_events_batch([self._ev()], "2026-06-08T10:00:00Z")

        conn = sqlite3.connect(str(temp_db))
        count = conn.execute("SELECT COUNT(*) FROM sync_outbox").fetchone()[0]
        conn.close()
        assert count == 0

    def test_batch_inserts_multiple_events(self, temp_db, monkeypatch) -> None:
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "false")
        from config.settings import get_settings

        get_settings.cache_clear()

        from infrastructure.ai_db import insert_recognition_events_batch

        events = [self._ev(user_id=i) for i in range(1, 4)]
        results = insert_recognition_events_batch(events, "2026-06-08T10:00:00Z")

        assert len(results) == 3

        conn = sqlite3.connect(str(temp_db))
        count = conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0]
        conn.close()
        assert count == 3

    def test_returns_uuid_pairs(self, temp_db, monkeypatch) -> None:
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "false")
        from config.settings import get_settings

        get_settings.cache_clear()

        from infrastructure.ai_db import insert_recognition_events_batch

        results = insert_recognition_events_batch([self._ev()], "2026-06-08T10:00:00Z")

        assert len(results) == 1
        event_id, outbox_id = results[0]
        assert isinstance(event_id, UUID)
        assert outbox_id is None  # sync disabled


# ── exists_recent_event (deduplication) ───────────────────────────────────────


class TestDeduplication:
    def test_recent_event_returns_true(self, temp_db) -> None:
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO recognition_events "
            "(id, user_id, full_name, role, seen_at, camera_id, confidence, status) "
            "VALUES (?, 7, 'X', 'staff', datetime('now'), 3, 0.9, 'pending')",
            (str(uuid4()),),
        )
        conn.commit()
        conn.close()

        import infrastructure.ai_db as ai_db

        # Reset connection so it reads from the same temp DB file
        if ai_db._ai_conn:
            ai_db._ai_conn.close()
            ai_db._ai_conn = None

        from infrastructure.ai_db import exists_recent_event

        assert exists_recent_event(user_id=7, camera_id=3, within_seconds=60) is True

    def test_no_event_returns_false(self, temp_db) -> None:
        from infrastructure.ai_db import exists_recent_event

        assert exists_recent_event(user_id=99, camera_id=1, within_seconds=60) is False

    def test_different_camera_returns_false(self, temp_db) -> None:
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO recognition_events "
            "(id, user_id, full_name, role, seen_at, camera_id, confidence, status) "
            "VALUES (?, 5, 'Y', 'staff', datetime('now'), 1, 0.9, 'pending')",
            (str(uuid4()),),
        )
        conn.commit()
        conn.close()

        import infrastructure.ai_db as ai_db

        if ai_db._ai_conn:
            ai_db._ai_conn.close()
            ai_db._ai_conn = None

        from infrastructure.ai_db import exists_recent_event

        # Same user, different camera → not a duplicate
        assert exists_recent_event(user_id=5, camera_id=2, within_seconds=60) is False


# ── Full pipeline integration test ────────────────────────────────────────────


class TestProcessFrameEndToEnd:
    """Tests _process_frame with a mocked FacePipeline — no GPU required.

    Scenario:
      1. Insert a user with a known 512-dim embedding in the DB.
      2. Run min_hits=2 frames where the fake pipeline returns that embedding
         → track becomes confirmed and recognized.
      3. Run max_lost+1=3 empty frames (no detections)
         → confirmed track expires.
      4. Verify: recognition_events row inserted, sync_outbox created,
         outbox payload has visit_type=2 (EXIT instance).
    """

    def test_recognition_event_written_on_track_expiry(self, temp_db, monkeypatch) -> None:
        import infrastructure.ai_db as ai_db
        import workers.ai_worker as ai_worker
        from pipeline.face_pipeline import BBox, FaceDetection
        from pipeline.bytetrack import BYTETracker
        from workers.ai_worker import _process_frame

        KNOWN_EMB = _rand_emb()
        USER_ID = 101
        CAMERA_ID = 7
        MIN_HITS = 2
        MAX_LOST = 2

        # User with sammu_user_id ≠ user_id → local_only=False → outbox created
        _insert_user(temp_db, USER_ID, "Sarvar Narzullayev", KNOWN_EMB, sammu_user_id=USER_ID + 500)
        ai_db._faiss_store.invalidate()

        # Settings for this test
        monkeypatch.setenv("AI_CONFIDENCE_THRESHOLD", "0.5")
        monkeypatch.setenv("AI_MIN_FRAME_BRIGHTNESS", "0")  # allow pure-black test frame
        monkeypatch.setenv("AI_DEDUPE_WINDOW_SECONDS", "10")
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        monkeypatch.setenv("SYNC_DEFAULT_VISIT_TYPE", "2")  # EXIT instance
        monkeypatch.setenv("SAVE_SNAPSHOTS", "false")
        from config.settings import get_settings

        get_settings.cache_clear()

        # Fake pipeline: always returns one face with KNOWN_EMB
        class _FakePipeline:
            def analyze(self, frame: np.ndarray) -> list[FaceDetection]:
                return [
                    FaceDetection(
                        bbox=BBox(100, 100, 80, 80),
                        landmarks=None,
                        detection_score=0.95,
                        embedding=KNOWN_EMB,
                    )
                ]

            def warmup(self) -> None: ...

        class _EmptyPipeline:
            def analyze(self, frame: np.ndarray) -> list[FaceDetection]:
                return []

            def warmup(self) -> None: ...

        # Reset tracker registry + inject small-parameter tracker
        import time as _time

        ai_worker._trackers.clear()
        ai_worker._tracker_last_active.clear()
        ai_worker._trackers[CAMERA_ID] = BYTETracker(max_lost=MAX_LOST, min_hits=MIN_HITS)
        ai_worker._tracker_last_active[CAMERA_ID] = _time.monotonic()  # mark as fresh

        black_frame = np.zeros((480, 640, 3), dtype=np.uint8)

        # Phase 1: detection present — track confirms & gets recognized
        monkeypatch.setattr(ai_worker, "_pipeline_instance", _FakePipeline())
        for _ in range(MIN_HITS):
            events, _ = _process_frame(CAMERA_ID, black_frame)
            assert events == [], "Must not emit events while track is still active"

        # Phase 2: detection gone — track expires after max_lost+1 frames
        monkeypatch.setattr(ai_worker, "_pipeline_instance", _EmptyPipeline())
        all_events: list[dict[str, Any]] = []
        for _ in range(MAX_LOST + 1):
            events, _ = _process_frame(CAMERA_ID, black_frame)
            all_events.extend(events)

        # ── Assertions ────────────────────────────────────────────────────────
        assert len(all_events) == 1, (
            f"Expected exactly 1 recognition event on track expiry, got {len(all_events)}"
        )
        ev = all_events[0]
        assert ev["type"] == "face.recognized"
        assert ev["data"]["user_id"] == USER_ID
        assert ev["data"]["full_name"] == "Sarvar Narzullayev"
        assert ev["data"]["confidence"] > 0.5

        # DB must have one recognition_events row
        conn = sqlite3.connect(str(temp_db))
        re_count = conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0]
        outbox_row = conn.execute("SELECT payload FROM sync_outbox LIMIT 1").fetchone()
        conn.close()

        assert re_count == 1, "recognition_events row not found in DB"
        assert outbox_row is not None, "sync_outbox row missing — visit will never reach sammu.uz"

        payload = json.loads(outbox_row[0])
        assert payload["visit_type"] == 2, (
            f"EXIT instance must write visit_type=2 to tb_user_visit; got {payload.get('visit_type')}"
        )
        assert payload["sammu_user_id"] == USER_ID + 500

    def test_dark_frame_skipped(self, temp_db, monkeypatch) -> None:
        """Frame with mean brightness below threshold must not trigger pipeline."""
        import workers.ai_worker as ai_worker
        from workers.ai_worker import _process_frame

        monkeypatch.setenv("AI_MIN_FRAME_BRIGHTNESS", "50")
        from config.settings import get_settings

        get_settings.cache_clear()

        call_count = {"n": 0}

        class _CountingPipeline:
            def analyze(self, frame):
                call_count["n"] += 1
                return []

            def warmup(self): ...

        monkeypatch.setattr(ai_worker, "_pipeline_instance", _CountingPipeline())

        # Pure-black frame: mean=0 < 50 → should be skipped
        black_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        events, _ = _process_frame(99, black_frame)

        assert events == []
        assert call_count["n"] == 0, "Pipeline must not be called for dark frames"

    def test_dedup_blocks_second_event_in_window(self, temp_db, monkeypatch) -> None:
        """If the same user+camera was seen within AI_DEDUPE_WINDOW_SECONDS,
        the second expiry must not produce a DB row or event."""
        import infrastructure.ai_db as ai_db
        import workers.ai_worker as ai_worker
        from pipeline.face_pipeline import BBox, FaceDetection
        from pipeline.bytetrack import BYTETracker
        from workers.ai_worker import _process_frame

        KNOWN_EMB = _rand_emb()
        USER_ID = 200
        CAMERA_ID = 8
        MIN_HITS = 2
        MAX_LOST = 2

        _insert_user(temp_db, USER_ID, "Dedupe Test", KNOWN_EMB, sammu_user_id=USER_ID + 500)
        ai_db._faiss_store.invalidate()

        monkeypatch.setenv("AI_CONFIDENCE_THRESHOLD", "0.5")
        monkeypatch.setenv("AI_MIN_FRAME_BRIGHTNESS", "0")
        monkeypatch.setenv("AI_DEDUPE_WINDOW_SECONDS", "3600")  # 1-hour window
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "false")
        monkeypatch.setenv("SAVE_SNAPSHOTS", "false")
        from config.settings import get_settings

        get_settings.cache_clear()

        class _FP:
            def analyze(self, frame):
                return [FaceDetection(BBox(100, 100, 80, 80), None, 0.9, KNOWN_EMB)]

            def warmup(self): ...

        class _EP:
            def analyze(self, frame):
                return []

            def warmup(self): ...

        black = np.zeros((480, 640, 3), dtype=np.uint8)

        def _run_cycle(pipeline_with, pipeline_empty):
            import time as _time

            ai_worker._trackers[CAMERA_ID] = BYTETracker(MAX_LOST, MIN_HITS)
            ai_worker._tracker_last_active[CAMERA_ID] = _time.monotonic()  # mark as fresh
            monkeypatch.setattr(ai_worker, "_pipeline_instance", pipeline_with)
            for _ in range(MIN_HITS):
                _process_frame(CAMERA_ID, black)
            monkeypatch.setattr(ai_worker, "_pipeline_instance", pipeline_empty)
            evs = []
            for _ in range(MAX_LOST + 1):
                e, _ = _process_frame(CAMERA_ID, black)
                evs.extend(e)
            return evs

        # First cycle → event emitted
        first = _run_cycle(_FP(), _EP())
        assert len(first) == 1, "First recognition should emit an event"

        # Second cycle (same user, camera, within 1-hour window) → deduped
        second = _run_cycle(_FP(), _EP())
        assert second == [], "Second recognition within dedup window must be suppressed"


# ── upsert_user ON CONFLICT logic ─────────────────────────────────────────────


class TestUpsertUser:
    """Tests for the enrollment_status ON CONFLICT logic in upsert_user.

    This is the most complex SQL in the codebase. It controls whether the
    enrollment worker retries a user after their photo changes.
    """

    def _read_user(self, db_file: Any, user_id: int) -> dict | None:
        conn = sqlite3.connect(str(db_file))
        row = conn.execute(
            "SELECT full_name, enrollment_status, enrollment_failure_reason, embedding "
            "FROM users WHERE id=?",
            (user_id,),
        ).fetchone()
        conn.close()
        if row is None:
            return None
        return {
            "full_name": row[0],
            "enrollment_status": row[1],
            "enrollment_failure_reason": row[2],
            "embedding": row[3],
        }

    def test_new_user_inserted_as_pending(self, temp_db) -> None:
        from infrastructure.ai_db import upsert_user

        upsert_user(
            {"id": 1, "full_name": "Ali Vali", "role": "student", "photo_url": "http://photo.jpg"}
        )
        u = self._read_user(temp_db, 1)
        assert u is not None
        assert u["enrollment_status"] == "pending"
        assert u["full_name"] == "Ali Vali"

    def test_update_preserves_complete_status(self, temp_db) -> None:
        """Batch sync must NOT reset a successfully enrolled user back to pending.
        If it did, users would be re-enrolled every 6 hours unnecessarily."""
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, photo_url, enrollment_status) "
            "VALUES (1, 'Old Name', 'staff', 1, 'http://photo.jpg', 'complete')"
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import upsert_user

        upsert_user(
            {"id": 1, "full_name": "New Name", "role": "staff", "photo_url": "http://photo.jpg"}
        )

        u = self._read_user(temp_db, 1)
        assert u["enrollment_status"] == "complete"  # not reset
        assert u["full_name"] == "New Name"  # metadata updated

    def test_no_photo_same_url_stays_no_photo(self, temp_db) -> None:
        """A no_photo user must not be retried if the photo URL hasn't changed
        — the next sync would hit the same 404 or placeholder."""
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, photo_url, "
            "enrollment_status, enrollment_failure_reason) "
            "VALUES (1, 'X', 'staff', 1, 'http://same.jpg', 'no_photo', 'photo_404')"
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import upsert_user

        upsert_user({"id": 1, "full_name": "X", "role": "staff", "photo_url": "http://same.jpg"})

        u = self._read_user(temp_db, 1)
        assert u["enrollment_status"] == "no_photo"
        assert u["enrollment_failure_reason"] == "photo_404"  # preserved

    def test_no_photo_new_url_resets_to_pending(self, temp_db) -> None:
        """CRITICAL: When a no_photo user uploads a real photo (URL changes),
        enrollment_status must reset to 'pending' so the next sync retries.
        Without this fix a user who finally adds a photo would never get enrolled."""
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, photo_url, "
            "enrollment_status, enrollment_failure_reason) "
            "VALUES (1, 'X', 'staff', 1, 'http://old.jpg', 'no_photo', 'photo_404')"
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import upsert_user

        upsert_user(
            {"id": 1, "full_name": "X", "role": "staff", "photo_url": "http://new.jpg"}
        )  # URL changed — user uploaded a real photo

        u = self._read_user(temp_db, 1)
        assert u["enrollment_status"] == "pending", "New photo URL must trigger re-enrollment"
        assert u["enrollment_failure_reason"] is None, (
            "Failure reason must be cleared when retrying"
        )

    def test_failed_same_photo_stays_failed(self, temp_db) -> None:
        """A genuine failure (e.g. face_not_detected) must not be retried if the
        photo URL hasn't changed — the next sync would fail for the same reason."""
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, photo_url, "
            "enrollment_status, enrollment_failure_reason) "
            "VALUES (1, 'X', 'staff', 1, 'http://same.jpg', 'failed', 'face_not_detected')"
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import upsert_user

        upsert_user({"id": 1, "full_name": "X", "role": "staff", "photo_url": "http://same.jpg"})

        u = self._read_user(temp_db, 1)
        assert u["enrollment_status"] == "failed"
        assert u["enrollment_failure_reason"] == "face_not_detected"  # preserved

    def test_failed_new_photo_resets_to_pending(self, temp_db) -> None:
        """CRITICAL: When a failed user gets a new photo URL, enrollment_status
        must reset to 'pending' so the next batch sync retries the enrollment.
        Without this fix a user with a corrected photo would never get enrolled."""
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, photo_url, "
            "enrollment_status, enrollment_failure_reason) "
            "VALUES (1, 'X', 'staff', 1, 'http://old.jpg', 'failed', 'face_not_detected')"
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import upsert_user

        upsert_user(
            {"id": 1, "full_name": "X", "role": "staff", "photo_url": "http://new.jpg"}
        )  # URL changed

        u = self._read_user(temp_db, 1)
        assert u["enrollment_status"] == "pending", "New photo must trigger re-enrollment attempt"
        assert u["enrollment_failure_reason"] is None, (
            "Failure reason must be cleared when retrying"
        )

    def test_embedding_not_overwritten_on_metadata_update(self, temp_db) -> None:
        """upsert_user must never touch the embedding column — that belongs to
        upsert_user_embedding after a successful face detection."""
        saved_emb = np.random.default_rng().standard_normal(512).astype(np.float32).tobytes()
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, embedding, enrollment_status) "
            "VALUES (1, 'Old', 'staff', 1, ?, 'complete')",
            (saved_emb,),
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import upsert_user

        upsert_user({"id": 1, "full_name": "Updated Name", "role": "staff"})

        u = self._read_user(temp_db, 1)
        assert u["embedding"] == saved_emb, "Embedding must not be overwritten by upsert_user"


# ── upsert_user_embedding ──────────────────────────────────────────────────────


class TestUpsertUserEmbedding:
    def test_saves_embedding_and_marks_complete(self, temp_db) -> None:
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, enrollment_status) "
            "VALUES (1, 'Ali', 'staff', 1, 'pending')"
        )
        conn.commit()
        conn.close()

        emb = np.random.default_rng().standard_normal(512).astype(np.float32)
        from infrastructure.ai_db import upsert_user_embedding

        upsert_user_embedding(1, emb.tobytes())

        conn = sqlite3.connect(str(temp_db))
        row = conn.execute(
            "SELECT enrollment_status, enrollment_failure_reason, length(embedding) FROM users WHERE id=1"
        ).fetchone()
        conn.close()

        assert row[0] == "complete"
        assert row[1] is None  # failure_reason cleared
        assert row[2] == 512 * 4  # 512 float32 = 2048 bytes

    def test_invalidates_faiss_after_save(self, temp_db) -> None:
        """After embedding is written, the FAISS index must be rebuilt on next search."""
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, enrollment_status) "
            "VALUES (1, 'Ali', 'staff', 1, 'pending')"
        )
        conn.commit()
        conn.close()

        import infrastructure.ai_db as ai_db

        ai_db._faiss_store._dirty = False  # simulate a clean, empty index

        emb = _rand_emb()
        from infrastructure.ai_db import upsert_user_embedding

        upsert_user_embedding(1, emb.tobytes())

        # The store must now be dirty so it rebuilds on next search
        assert ai_db._faiss_store._dirty is True

        # Next search must find the newly enrolled user
        results = ai_db._faiss_store.search(emb.tobytes(), threshold=0.8, top_k=1)
        assert len(results) == 1
        assert results[0]["user_id"] == 1


# ── Enrollment helpers ─────────────────────────────────────────────────────────


class TestEnrollmentHelpers:
    def test_mark_enrollment_failed_sets_reason(self, temp_db) -> None:
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active) VALUES (1, 'X', 'staff', 1)"
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import mark_enrollment_failed

        mark_enrollment_failed(1, "face_not_detected", log=False)

        conn = sqlite3.connect(str(temp_db))
        row = conn.execute(
            "SELECT enrollment_status, enrollment_failure_reason FROM users WHERE id=1"
        ).fetchone()
        conn.close()

        assert row[0] == "failed"
        assert row[1] == "face_not_detected"

    def test_mark_enrollment_no_photo_sets_status(self, temp_db) -> None:
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active) VALUES (1, 'X', 'staff', 1)"
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import mark_enrollment_no_photo

        mark_enrollment_no_photo(1, "photo_404")

        conn = sqlite3.connect(str(temp_db))
        row = conn.execute(
            "SELECT enrollment_status, enrollment_failure_reason FROM users WHERE id=1"
        ).fetchone()
        conn.close()

        assert row[0] == "no_photo"
        assert row[1] == "photo_404"

    def test_get_user_enrollment_state_returns_correct_fields(self, temp_db) -> None:
        emb = np.zeros(512, dtype=np.float32).tobytes()
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, photo_url, "
            "enrollment_status, enrollment_failure_reason, embedding) "
            "VALUES (1, 'X', 'staff', 1, 'http://p.jpg', 'complete', NULL, ?)",
            (emb,),
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import get_user_enrollment_state

        state = get_user_enrollment_state(1)

        assert state is not None
        assert state["enrollment_status"] == "complete"
        assert state["enrollment_failure_reason"] is None
        assert state["photo_url"] == "http://p.jpg"
        assert state["has_embedding"] == 1

    def test_get_user_enrollment_state_returns_none_for_missing_user(self, temp_db) -> None:
        from infrastructure.ai_db import get_user_enrollment_state

        assert get_user_enrollment_state(9999) is None

    def test_has_embedding_false_when_no_embedding(self, temp_db) -> None:
        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, enrollment_status) "
            "VALUES (1, 'X', 'staff', 1, 'pending')"
        )
        conn.commit()
        conn.close()

        from infrastructure.ai_db import get_user_enrollment_state

        state = get_user_enrollment_state(1)
        assert state["has_embedding"] == 0


# ── DB stats / health functions ────────────────────────────────────────────────


class TestDBStats:
    def test_count_outbox_pending(self, temp_db) -> None:
        from infrastructure.ai_db import count_outbox_pending

        assert count_outbox_pending() == 0

        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO sync_outbox (id, event_id, payload, status, retry_count) "
            "VALUES (?, ?, '{}', 'pending', 0)",
            (str(uuid4()), str(uuid4())),
        )
        conn.commit()
        conn.close()

        assert count_outbox_pending() == 1

    def test_count_enrollment_pending(self, temp_db) -> None:
        from infrastructure.ai_db import count_enrollment_pending

        assert count_enrollment_pending() == 0

        conn = sqlite3.connect(str(temp_db))
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, enrollment_status) "
            "VALUES (1, 'X', 'staff', 1, 'pending')"
        )
        conn.commit()
        conn.close()

        assert count_enrollment_pending() == 1

    def test_count_users_with_embedding(self, temp_db) -> None:
        from infrastructure.ai_db import count_users_with_embedding

        assert count_users_with_embedding() == 0

        emb = np.zeros(512, dtype=np.float32).tobytes()
        conn = sqlite3.connect(str(temp_db))
        conn.executemany(
            "INSERT INTO users (id, full_name, role, is_active, embedding) VALUES (?, 'X', 'staff', 1, ?)",
            [(1, emb), (2, None)],
        )
        conn.commit()
        conn.close()

        assert count_users_with_embedding() == 1

    def test_is_db_accessible_returns_true(self, temp_db) -> None:
        from infrastructure.ai_db import is_db_accessible

        assert is_db_accessible() is True
