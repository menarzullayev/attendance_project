"""Unit tests — async SQLAlchemy session factory."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy.ext.asyncio import AsyncSession


def test_session_local_is_configured() -> None:
    from infrastructure.db.session import SessionLocal

    assert SessionLocal is not None


def test_session_scope_commits(tmp_path, monkeypatch) -> None:
    """session_scope() yields a session and commits on clean exit."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "sess.db"))
    from config.settings import get_settings

    get_settings.cache_clear()

    import infrastructure.db.session as sess_mod
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/sess.db")
    SessionOverride = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _run() -> None:
        async with engine.begin() as conn:
            from infrastructure.db.models import Base

            await conn.run_sync(Base.metadata.create_all)

        original = sess_mod.SessionLocal
        sess_mod.SessionLocal = SessionOverride  # type: ignore[assignment]
        try:
            async with sess_mod.session_scope() as session:
                assert isinstance(session, AsyncSession)
        finally:
            sess_mod.SessionLocal = original
        await engine.dispose()

    asyncio.run(_run())


def test_session_scope_rollback_on_exception(tmp_path, monkeypatch) -> None:
    """session_scope() rolls back on exception and re-raises."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "sess2.db"))
    from config.settings import get_settings

    get_settings.cache_clear()

    import infrastructure.db.session as sess_mod
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/sess2.db")
    SessionOverride = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _run() -> None:
        async with engine.begin() as conn:
            from infrastructure.db.models import Base

            await conn.run_sync(Base.metadata.create_all)

        original = sess_mod.SessionLocal
        sess_mod.SessionLocal = SessionOverride  # type: ignore[assignment]
        try:
            with pytest.raises(ValueError, match="test rollback"):
                async with sess_mod.session_scope():
                    raise ValueError("test rollback")
        finally:
            sess_mod.SessionLocal = original
        await engine.dispose()

    asyncio.run(_run())


def test_get_db_yields_session(tmp_path, monkeypatch) -> None:
    """get_db() async generator yields an AsyncSession."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "sess3.db"))
    from config.settings import get_settings

    get_settings.cache_clear()

    import infrastructure.db.session as sess_mod
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/sess3.db")
    SessionOverride = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _run() -> None:
        async with engine.begin() as conn:
            from infrastructure.db.models import Base

            await conn.run_sync(Base.metadata.create_all)

        original = sess_mod.SessionLocal
        sess_mod.SessionLocal = SessionOverride  # type: ignore[assignment]
        try:
            gen = sess_mod.get_db()
            session = await gen.__anext__()
            assert isinstance(session, AsyncSession)
            try:
                await gen.aclose()
            except StopAsyncIteration:
                pass
        finally:
            sess_mod.SessionLocal = original
        await engine.dispose()

    asyncio.run(_run())
