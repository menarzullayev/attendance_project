"""API endpoint integration tests — uses FastAPI TestClient with real SQLite.

Creates a per-test in-memory SQLite DB and overrides the get_db dependency.
Workers (camera, AI, enrollment) are background tasks — they start then quickly
fail or idle; they do not affect these endpoint tests.
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from infrastructure.db.models import Base


# ── Per-test async SQLite engine + schema ─────────────────────────────────────


@pytest.fixture()
def api_client(tmp_path):
    """Create a fresh SQLite DB, override get_db, yield (TestClient, db_path)."""
    db_file = tmp_path / "api.db"
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_file}",
        echo=False,
        connect_args={"check_same_thread": False},
    )

    async def _setup() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_setup())

    SessionOverride: async_sessionmaker[AsyncSession] = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )

    async def _override_get_db():
        async with SessionOverride() as session:
            yield session

    from main import app
    from infrastructure.db.session import get_db

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app, raise_server_exceptions=True)

    yield client, db_file

    app.dependency_overrides.clear()
    asyncio.run(engine.dispose())


# ── Seed helpers ──────────────────────────────────────────────────────────────


def _seed_users(db_file: Any, rows: list[dict]) -> None:
    conn = sqlite3.connect(str(db_file))
    now = datetime.now(timezone.utc).isoformat()
    for r in rows:
        conn.execute(
            "INSERT INTO users (id, full_name, role, is_active, synced_at, "
            "enrollment_status, faculty_id, department_id, group_id) "
            "VALUES (?, ?, ?, ?, ?, 'complete', ?, ?, ?)",
            (
                r["id"],
                r["full_name"],
                r.get("role", "staff"),
                1 if r.get("is_active", True) else 0,
                now,
                r.get("faculty_id"),
                r.get("department_id"),
                r.get("group_id"),
            ),
        )
    conn.commit()
    conn.close()


def _seed_events(db_file: Any, rows: list[dict]) -> None:
    conn = sqlite3.connect(str(db_file))
    for r in rows:
        conn.execute(
            "INSERT INTO recognition_events "
            "(id, user_id, full_name, role, seen_at, camera_id, confidence, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')",
            (
                str(uuid4()),
                r["user_id"],
                r.get("full_name", "Test User"),
                r.get("role", "staff"),
                r["seen_at"],
                r.get("camera_id", 1),
                r.get("confidence", 0.85),
            ),
        )
    conn.commit()
    conn.close()


# ── /api/v1/attendance ────────────────────────────────────────────────────────


class TestAttendanceEndpoints:
    def test_events_empty_db(self, api_client) -> None:
        client, _ = api_client
        resp = client.get("/api/v1/attendance/events")
        assert resp.status_code == 200
        data = resp.json()
        assert data["items"] == []
        assert data["limit"] == 100
        assert data["offset"] == 0

    def test_events_returns_all_rows(self, api_client) -> None:
        client, db_file = api_client
        ts = "2026-06-08 10:00:00"
        _seed_events(
            db_file,
            [
                {"user_id": 1, "full_name": "A", "seen_at": ts},
                {"user_id": 2, "full_name": "B", "seen_at": ts},
            ],
        )

        resp = client.get("/api/v1/attendance/events")
        assert resp.status_code == 200
        assert len(resp.json()["items"]) == 2

    def test_events_filter_by_user_id(self, api_client) -> None:
        client, db_file = api_client
        ts = "2026-06-08 10:00:00"
        _seed_events(
            db_file,
            [
                {"user_id": 1, "full_name": "A", "seen_at": ts},
                {"user_id": 2, "full_name": "B", "seen_at": ts},
                {"user_id": 1, "full_name": "A", "seen_at": ts},
            ],
        )

        resp = client.get("/api/v1/attendance/events?user_id=1")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 2
        assert all(i["user_id"] == 1 for i in items)

    def test_events_filter_by_camera_id(self, api_client) -> None:
        client, db_file = api_client
        ts = "2026-06-08 10:00:00"
        _seed_events(
            db_file,
            [
                {"user_id": 1, "full_name": "A", "seen_at": ts, "camera_id": 1},
                {"user_id": 2, "full_name": "B", "seen_at": ts, "camera_id": 2},
            ],
        )

        resp = client.get("/api/v1/attendance/events?camera_id=2")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["camera_id"] == 2

    def test_events_filter_by_since_and_until(self, api_client) -> None:
        client, db_file = api_client
        _seed_events(
            db_file,
            [
                {"user_id": 1, "full_name": "A", "seen_at": "2026-06-01 10:00:00"},
                {"user_id": 2, "full_name": "B", "seen_at": "2026-06-10 10:00:00"},
                {"user_id": 3, "full_name": "C", "seen_at": "2026-06-20 10:00:00"},
            ],
        )
        resp = client.get(
            "/api/v1/attendance/events?since=2026-06-05T00:00:00&until=2026-06-15T00:00:00"
        )
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["user_id"] == 2

    def test_events_pagination(self, api_client) -> None:
        client, db_file = api_client
        ts = "2026-06-08 10:00:00"
        _seed_events(
            db_file, [{"user_id": i, "full_name": f"U{i}", "seen_at": ts} for i in range(5)]
        )

        resp = client.get("/api/v1/attendance/events?limit=2&offset=0")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) == 2
        assert data["limit"] == 2

        resp2 = client.get("/api/v1/attendance/events?limit=2&offset=2")
        assert resp2.status_code == 200
        assert len(resp2.json()["items"]) == 2


# ── /api/v1/users ─────────────────────────────────────────────────────────────


class TestUserEndpoints:
    def test_list_users_empty_db(self, api_client) -> None:
        client, _ = api_client
        resp = client.get("/api/v1/users")
        assert resp.status_code == 200
        data = resp.json()
        assert data["items"] == []
        assert data["total"] == 0

    def test_list_users_returns_active_users(self, api_client) -> None:
        client, db_file = api_client
        _seed_users(
            db_file,
            [
                {"id": 1, "full_name": "Ali", "role": "student", "is_active": True},
                {"id": 2, "full_name": "Vali", "role": "teacher", "is_active": True},
            ],
        )

        resp = client.get("/api/v1/users")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 2
        names = {u["full_name"] for u in data["items"]}
        assert names == {"Ali", "Vali"}

    def test_list_users_excludes_inactive(self, api_client) -> None:
        client, db_file = api_client
        _seed_users(
            db_file,
            [
                {"id": 1, "full_name": "Active", "is_active": True},
                {"id": 2, "full_name": "Inactive", "is_active": False},
            ],
        )

        resp = client.get("/api/v1/users")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["items"][0]["full_name"] == "Active"

    def test_list_users_filter_by_role(self, api_client) -> None:
        client, db_file = api_client
        _seed_users(
            db_file,
            [
                {"id": 1, "full_name": "Student A", "role": "student"},
                {"id": 2, "full_name": "Teacher B", "role": "teacher"},
            ],
        )

        resp = client.get("/api/v1/users?role=student")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["role"] == "student"

    def test_get_user_returns_correct_data(self, api_client) -> None:
        client, db_file = api_client
        _seed_users(db_file, [{"id": 42, "full_name": "Sarvar", "role": "teacher"}])

        resp = client.get("/api/v1/users/42")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == 42
        assert data["full_name"] == "Sarvar"
        assert data["role"] == "teacher"

    def test_get_user_404_for_missing(self, api_client) -> None:
        client, _ = api_client
        resp = client.get("/api/v1/users/9999")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_users_pagination(self, api_client) -> None:
        client, db_file = api_client
        _seed_users(db_file, [{"id": i, "full_name": f"User {i}"} for i in range(1, 6)])

        resp = client.get("/api/v1/users?limit=2&offset=0")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 5  # total across all pages
        assert len(data["items"]) == 2  # page size
        assert data["limit"] == 2

    def test_list_users_filter_by_faculty_id(self, api_client) -> None:
        client, db_file = api_client
        _seed_users(
            db_file,
            [
                {"id": 1, "full_name": "A", "faculty_id": 10},
                {"id": 2, "full_name": "B", "faculty_id": 20},
            ],
        )
        resp = client.get("/api/v1/users?faculty_id=10")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["faculty_id"] == 10

    def test_list_users_filter_by_department_id(self, api_client) -> None:
        client, db_file = api_client
        _seed_users(
            db_file,
            [
                {"id": 1, "full_name": "A", "department_id": 5},
                {"id": 2, "full_name": "B", "department_id": 6},
            ],
        )
        resp = client.get("/api/v1/users?department_id=5")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["department_id"] == 5

    def test_list_users_filter_by_group_id(self, api_client) -> None:
        client, db_file = api_client
        _seed_users(
            db_file,
            [
                {"id": 1, "full_name": "A", "group_id": 100},
                {"id": 2, "full_name": "B", "group_id": 200},
            ],
        )
        resp = client.get("/api/v1/users?group_id=100")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["group_id"] == 100

    def test_list_users_filter_by_search(self, api_client) -> None:
        client, db_file = api_client
        _seed_users(
            db_file,
            [
                {"id": 1, "full_name": "Sarvar Karimov"},
                {"id": 2, "full_name": "Jasur Toshmatov"},
            ],
        )
        resp = client.get("/api/v1/users?search=sarvar")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1
        assert "Sarvar" in items[0]["full_name"]
