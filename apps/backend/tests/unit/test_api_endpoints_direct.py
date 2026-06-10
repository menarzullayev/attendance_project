"""Direct async calls to FastAPI endpoint functions (bypass TestClient/anyio).

TestClient + anyio sometimes misses sequential lines after `await` in async
endpoints under Python 3.12. Calling the function directly via asyncio.run()
fixes the coverage tracking gap.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4


# ── users.py — list_users ─────────────────────────────────────────────────────


class TestListUsersDirect:
    def test_empty_result(self) -> None:
        """Lines 75-78: order_by, execute, return UserListResponse."""
        from presentation.api.v1.users import list_users

        mock_db = AsyncMock()
        count_result = MagicMock()
        count_result.scalar_one.return_value = 0
        rows_result = MagicMock()
        rows_result.scalars.return_value.all.return_value = []
        mock_db.execute.side_effect = [count_result, rows_result]

        result = asyncio.run(list_users(db=mock_db, limit=100, offset=0))
        assert result.total == 0
        assert result.items == []
        assert result.limit == 100
        assert result.offset == 0

    def test_with_rows(self) -> None:
        """Lines 75-78: rows returned and mapped to UserOut."""
        from presentation.api.v1.users import list_users

        mock_user = MagicMock()
        mock_user.id = 1
        mock_user.full_name = "Alice"
        mock_user.role = "student"
        mock_user.group_id = 10
        mock_user.department_id = None
        mock_user.faculty_id = None
        mock_user.photo_url = None
        mock_user.is_active = True
        mock_user.synced_at = datetime(2026, 1, 1)

        mock_db = AsyncMock()
        count_result = MagicMock()
        count_result.scalar_one.return_value = 1
        rows_result = MagicMock()
        rows_result.scalars.return_value.all.return_value = [mock_user]
        mock_db.execute.side_effect = [count_result, rows_result]

        result = asyncio.run(list_users(db=mock_db, limit=100, offset=0))
        assert result.total == 1
        assert len(result.items) == 1
        assert result.items[0].full_name == "Alice"

    def test_with_filters(self) -> None:
        """Filters applied (role, faculty_id, search) — ensures filter branches + line 75."""
        from presentation.api.v1.users import list_users

        mock_db = AsyncMock()
        count_result = MagicMock()
        count_result.scalar_one.return_value = 0
        rows_result = MagicMock()
        rows_result.scalars.return_value.all.return_value = []
        mock_db.execute.side_effect = [count_result, rows_result]

        result = asyncio.run(
            list_users(
                db=mock_db,
                role="student",
                faculty_id=5,
                department_id=3,
                group_id=2,
                search="ali",
                limit=10,
                offset=0,
            )
        )
        assert result.total == 0


# ── attendance.py — list_events ───────────────────────────────────────────────


class TestListEventsDirect:
    def _make_event(self) -> MagicMock:
        e = MagicMock()
        e.id = uuid4()
        e.user_id = 1
        e.full_name = "Bob"
        e.role = "teacher"
        e.seen_at = datetime(2026, 1, 1, 9, 0)
        e.camera_id = 1
        e.confidence = 0.9
        e.snapshot_url = None
        return e

    def test_empty_result(self) -> None:
        """Line 66: return AttendanceEventsResponse."""
        from presentation.api.v1.attendance import list_events

        mock_db = AsyncMock()
        rows_result = MagicMock()
        rows_result.scalars.return_value.all.return_value = []
        mock_db.execute.return_value = rows_result

        result = asyncio.run(list_events(db=mock_db, limit=100, offset=0))
        assert result.items == []
        assert result.limit == 100
        assert result.offset == 0

    def test_with_rows(self) -> None:
        """Line 66: AttendanceEventsResponse with items populated."""
        from presentation.api.v1.attendance import list_events

        mock_db = AsyncMock()
        rows_result = MagicMock()
        rows_result.scalars.return_value.all.return_value = [self._make_event()]
        mock_db.execute.return_value = rows_result

        result = asyncio.run(list_events(db=mock_db, limit=100, offset=0))
        assert len(result.items) == 1
        assert result.items[0].full_name == "Bob"

    def test_with_all_filters(self) -> None:
        """All filters applied (user_id, camera_id, since, until)."""
        from presentation.api.v1.attendance import list_events

        mock_db = AsyncMock()
        rows_result = MagicMock()
        rows_result.scalars.return_value.all.return_value = []
        mock_db.execute.return_value = rows_result

        result = asyncio.run(
            list_events(
                db=mock_db,
                user_id=1,
                camera_id=2,
                since=datetime(2026, 1, 1),
                until=datetime(2026, 12, 31),
                limit=50,
                offset=0,
            )
        )
        assert result.items == []
