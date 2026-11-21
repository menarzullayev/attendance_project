"""Tests for the AI worker DB writer — DB-free.

Covers the P0.3 dedupe-SQL fix: psycopg3 rewrites %s placeholders, and a %s
inside a quoted SQL literal (the old `INTERVAL '%s seconds'`) is mangled into
`INTERVAL '$N seconds'`, which PostgreSQL rejects at runtime. The corrected
query uses make_interval(secs => %s) so the bind param sits outside any quoted
literal.
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from infrastructure import db_writer  # noqa: E402


class _FakeCursor:
    """Records the SQL + params; returns a configurable fetchone result."""

    def __init__(self, fetchone_result: Any) -> None:
        self.executed: list[tuple[str, Any]] = []
        self._fetchone_result = fetchone_result

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))

    def fetchone(self) -> Any:
        return self._fetchone_result


class _FakeConn:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor

    def cursor(self) -> _FakeCursor:
        return self._cursor


@contextmanager
def _patch_conn(monkeypatch: pytest.MonkeyPatch, cursor: _FakeCursor) -> Iterator[None]:
    """Patch db_writer._conn to yield a fake connection wrapping ``cursor``."""

    @contextmanager
    def fake_conn() -> Iterator[_FakeConn]:
        yield _FakeConn(cursor)

    monkeypatch.setattr(db_writer, "_conn", fake_conn)
    yield


class TestExistsRecentEventSQL:
    def test_sql_uses_make_interval_not_quoted_placeholder(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cur = _FakeCursor(fetchone_result=None)
        with _patch_conn(monkeypatch, cur):
            db_writer.exists_recent_event(1, 2, within_seconds=10)

        assert len(cur.executed) == 1
        sql, _ = cur.executed[0]
        # Fixed form must use make_interval ...
        assert "make_interval" in sql
        # ... and must NOT smuggle a %s inside a quoted INTERVAL literal.
        assert "INTERVAL '" not in sql
        assert "'%s" not in sql

    def test_params_passed_in_order(self, monkeypatch: pytest.MonkeyPatch) -> None:
        cur = _FakeCursor(fetchone_result=None)
        with _patch_conn(monkeypatch, cur):
            db_writer.exists_recent_event(7, 42, within_seconds=30)

        _, params = cur.executed[0]
        assert params == (7, 42, 30)

    def test_returns_true_when_row_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        cur = _FakeCursor(fetchone_result=(1,))
        with _patch_conn(monkeypatch, cur):
            assert db_writer.exists_recent_event(1, 2) is True

    def test_returns_false_when_no_row(self, monkeypatch: pytest.MonkeyPatch) -> None:
        cur = _FakeCursor(fetchone_result=None)
        with _patch_conn(monkeypatch, cur):
            assert db_writer.exists_recent_event(1, 2) is False


class TestExistsRecentEventClientSideBind:
    """Use psycopg's client-side query formatter to prove the corrected SQL
    binds 3 placeholders cleanly (the old form mangled %s -> $N inside quotes).

    The internal psycopg API is unstable across versions, so skip gracefully
    if it differs.
    """

    def test_corrected_sql_binds_three_placeholders(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        try:
            from psycopg._queries import PostgresQuery
            from psycopg.adapt import Transformer
        except Exception:
            pytest.skip("psycopg internal query API unavailable")

        # Capture the exact SQL string exists_recent_event executes.
        captured: dict[str, str] = {}
        cur = _FakeCursor(fetchone_result=None)
        original_execute = cur.execute

        def capture(sql: str, params: Any = None) -> None:
            captured["sql"] = sql
            original_execute(sql, params)

        cur.execute = capture  # type: ignore[method-assign]
        with _patch_conn(monkeypatch, cur):
            db_writer.exists_recent_event(1, 2, 10)

        sql_bytes = captured["sql"].encode()
        query = PostgresQuery(Transformer())
        # Must not raise — the corrected SQL is a valid 3-placeholder query.
        query.convert(sql_bytes, (1, 2, 10))

        converted = query.query
        assert b"$3" in converted
        assert b"make_interval" in converted
        # The third placeholder must be a real bind param, NOT trapped inside a
        # quoted literal like the old INTERVAL '$3 seconds'.
        assert b"'$3" not in converted
        assert b"INTERVAL '" not in converted
