"""Realtime events: WebSocket primary + SSE + Long-poll fallbacks.

All three transports read from the in-process asyncio event bus
(workers.event_bus) — no Redis Pub/Sub required.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from loguru import logger

from workers.event_bus import get_recent, subscribe


router = APIRouter()


# ─── WebSocket (primary) ───────────────────────────────────────────────────

@router.websocket("/ws/events")
async def ws_events(websocket: WebSocket) -> None:
    await websocket.accept()
    client = (
        f"{websocket.client.host}:{websocket.client.port}"
        if websocket.client else "unknown"
    )
    logger.bind(client=client).info("WS connected")

    await websocket.send_json({
        "type": "hello",
        "data": {"transport": "websocket"},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    try:
        async for event in subscribe():
            await websocket.send_json(event)
    except WebSocketDisconnect:
        logger.bind(client=client).info("WS disconnected")
    except Exception:
        logger.exception("WS error")
        try:
            await websocket.close(code=1011)
        except Exception:
            pass


# ─── Server-Sent Events (fallback 1) ──────────────────────────────────────

@router.get("/sse/events")
async def sse_events() -> StreamingResponse:
    async def gen():
        hello = json.dumps({
            "type": "hello",
            "data": {"transport": "sse"},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        yield f"data: {hello}\n\n".encode()
        async for event in subscribe():
            yield f"data: {json.dumps(event)}\n\n".encode()

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ─── Long polling (fallback 2) ────────────────────────────────────────────

@router.get("/poll/events")
async def poll_events(
    since: Annotated[str | None, Query(description="ISO timestamp")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    events = get_recent()
    if since:
        try:
            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
            events = [
                ev for ev in events
                if datetime.fromisoformat(
                    ev.get("timestamp", "").replace("Z", "+00:00")
                ) > since_dt
            ]
        except (ValueError, KeyError):
            pass
    return events[-limit:]
