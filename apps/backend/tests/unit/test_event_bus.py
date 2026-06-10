"""Unit tests — in-process asyncio event bus."""

from __future__ import annotations

import asyncio

import pytest

from workers import event_bus


def _reset_bus() -> None:
    event_bus._subscribers.clear()
    event_bus._recent.clear()


class TestPublish:
    def test_publishes_to_recent(self) -> None:
        _reset_bus()
        asyncio.run(event_bus.publish({"type": "ping"}))
        assert event_bus._recent == [{"type": "ping"}]

    def test_recent_capped_at_max(self) -> None:
        _reset_bus()
        for i in range(event_bus._MAX_RECENT + 5):
            asyncio.run(event_bus.publish({"i": i}))
        assert len(event_bus._recent) == event_bus._MAX_RECENT

    def test_publishes_to_subscriber_queue(self) -> None:
        _reset_bus()
        q: asyncio.Queue = asyncio.Queue(maxsize=10)
        event_bus._subscribers.append(q)

        asyncio.run(event_bus.publish({"x": 1}))

        assert q.qsize() == 1
        assert q.get_nowait() == {"x": 1}
        _reset_bus()

    def test_full_subscriber_queue_is_removed(self) -> None:
        _reset_bus()
        q: asyncio.Queue = asyncio.Queue(maxsize=1)
        q.put_nowait({"existing": True})
        event_bus._subscribers.append(q)

        asyncio.run(event_bus.publish({"overflow": True}))

        assert q not in event_bus._subscribers
        _reset_bus()


class TestGetRecent:
    def test_returns_copy(self) -> None:
        _reset_bus()
        asyncio.run(event_bus.publish({"a": 1}))
        recent = event_bus.get_recent()
        assert recent == [{"a": 1}]
        recent.clear()
        assert len(event_bus._recent) == 1
        _reset_bus()


class TestSubscribe:
    def test_subscribe_yields_published_events(self) -> None:
        _reset_bus()

        async def _run() -> list:
            collected = []
            gen = event_bus.subscribe()

            async def producer() -> None:
                await asyncio.sleep(0.02)
                await event_bus.publish({"msg": "hello"})

            task = asyncio.create_task(producer())
            # __anext__ starts generator (registers subscriber) then waits on q.get()
            item = await asyncio.wait_for(gen.__anext__(), timeout=2.0)
            collected.append(item)
            await gen.aclose()
            await task
            return collected

        result = asyncio.run(_run())
        assert result == [{"msg": "hello"}]
        _reset_bus()
