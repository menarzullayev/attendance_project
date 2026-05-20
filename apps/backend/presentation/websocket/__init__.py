"""WebSocket + SSE + Long-poll realtime endpoints."""

from __future__ import annotations

from .events import router as events_router

__all__ = ["events_router"]
