"""Realtime events: WebSocket primary + SSE + Long-poll fallbacks.

All three transports read from the same Redis Pub/Sub channel.
Per Q15: adaptive transport selection.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import AsyncIterator

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from loguru import logger

from infrastructure.redis import get_redis


CHANNEL = "attendance.events"

router = APIRouter()


async def _redis_subscriber() -> AsyncIterator[str]:
    """Async generator yielding messages from Redis Pub/Sub."""
    redis = get_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(CHANNEL)
    try:
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            data = message["data"]
            if isinstance(data, bytes):
                data = data.decode("utf-8")
            yield data
    finally:
        await pubsub.unsubscribe(CHANNEL)
        await pubsub.aclose()


# ─── WebSocket (primary) ───────────────────────────────────


@router.websocket("/ws/events")
async def ws_events(websocket: WebSocket) -> None:
    """Bidirectional WebSocket — primary realtime transport."""
    await websocket.accept()
    client = f"{websocket.client.host}:{websocket.client.port}" if websocket.client else "unknown"
    logger.bind(client=client).info("WS connected")

    # Send hello
    await websocket.send_json(
        {
            "type": "hello",
            "data": {"channel": CHANNEL},
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }
    )

    try:
        async for raw in _redis_subscriber():
            await websocket.send_text(raw)
    except WebSocketDisconnect:
        logger.bind(client=client).info("WS disconnected")
    except Exception:
        logger.exception("WS error")
        try:
            await websocket.close(code=1011)
        except Exception:
            pass


# ─── Server-Sent Events (fallback 1) ───────────────────────


@router.get("/sse/events")
async def sse_events() -> StreamingResponse:
    """SSE stream — works through HTTP proxies that block WebSocket."""

    async def gen() -> AsyncIterator[bytes]:
        # Initial hello
        hello = json.dumps(
            {
                "type": "hello",
                "data": {"channel": CHANNEL},
                "timestamp": datetime.utcnow().isoformat() + "Z",
            }
        )
        yield f"data: {hello}\n\n".encode()

        # Heartbeat task + subscription
        async for raw in _redis_subscriber():
            yield f"data: {raw}\n\n".encode()

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # disable Nginx buffering
            "Connection": "keep-alive",
        },
    )


# ─── Long polling (fallback 2) ─────────────────────────────


# In-memory buffer of recent events (last 100). For Phase 3 → Redis Streams.
_recent_buffer: list[dict] = []
_buffer_lock = asyncio.Lock()


async def _start_buffer_consumer() -> None:
    """Background task to fill the long-poll buffer from Redis."""
    async for raw in _redis_subscriber():
        try:
            event = json.loads(raw)
        except json.JSONDecodeError:
            continue
        async with _buffer_lock:
            _recent_buffer.append(event)
            # Cap at 100
            if len(_recent_buffer) > 100:
                _recent_buffer.pop(0)


@router.get("/poll/events")
async def poll_events(
    since: str | None = Query(default=None, description="ISO timestamp; only newer events"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict]:
    """Long-poll endpoint — returns events since timestamp."""
    async with _buffer_lock:
        events = list(_recent_buffer)

    if since:
        try:
            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
            events = [
                ev
                for ev in events
                if datetime.fromisoformat(ev.get("timestamp", "").replace("Z", "+00:00"))
                > since_dt
            ]
        except (ValueError, KeyError):
            pass

    return events[-limit:]
