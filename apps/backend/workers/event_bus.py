"""In-process asyncio event bus — replaces Redis Pub/Sub.

AI worker publishes; WebSocket/SSE handlers subscribe.
Works in single-process deployment with no external broker.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any


_subscribers: list[asyncio.Queue[dict]] = []
_recent: list[dict] = []
_MAX_RECENT = 100


async def publish(event: dict[str, Any]) -> None:
    """Broadcast event to all active subscribers."""
    _recent.append(event)
    if len(_recent) > _MAX_RECENT:
        _recent.pop(0)
    dead: list[asyncio.Queue[dict]] = []
    for q in _subscribers:
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            dead.append(q)
    for q in dead:
        with __import__("contextlib").suppress(ValueError):
            _subscribers.remove(q)


async def subscribe() -> AsyncIterator[dict]:
    """Async generator: yields events as they arrive."""
    q: asyncio.Queue[dict] = asyncio.Queue(maxsize=200)
    _subscribers.append(q)
    try:
        while True:
            yield await q.get()
    finally:
        with __import__("contextlib").suppress(ValueError):
            _subscribers.remove(q)


def get_recent() -> list[dict]:
    """Return a copy of the last _MAX_RECENT events (for long-poll)."""
    return list(_recent)
