"""API v1 + WebSocket/SSE routers."""

from __future__ import annotations

from fastapi import APIRouter

from presentation.websocket import events_router

from .analytics import router as analytics_router
from .attendance import router as attendance_router
from .audit import router as audit_router
from .auth import router as auth_router
from .cameras import router as cameras_router
from .faculties import router as faculties_router
from .health import router as health_router
from .internal import router as internal_router
from .manual_override import router as manual_override_router
from .metrics import router as metrics_router
from .reports import router as reports_router
from .shadow import router as shadow_router
from .users import router as users_router
from .stream import router as stream_router
from .webhooks import router as webhooks_router

api_v1 = APIRouter(prefix="/api/v1")
api_v1.include_router(health_router, tags=["health"])
api_v1.include_router(auth_router, prefix="/auth", tags=["auth"])
api_v1.include_router(users_router, prefix="/users", tags=["users"])
api_v1.include_router(attendance_router, prefix="/attendance", tags=["attendance"])
api_v1.include_router(reports_router, prefix="/reports", tags=["reports"])
api_v1.include_router(analytics_router, prefix="/analytics", tags=["analytics"])
api_v1.include_router(cameras_router, prefix="/cameras", tags=["cameras"])
api_v1.include_router(audit_router, prefix="/audit", tags=["audit"])
api_v1.include_router(faculties_router, tags=["org"])
api_v1.include_router(webhooks_router, prefix="/webhooks", tags=["webhooks"])
api_v1.include_router(internal_router, prefix="/internal", tags=["internal"])
api_v1.include_router(manual_override_router, prefix="/manual", tags=["manual-override"])
api_v1.include_router(shadow_router, prefix="/shadow", tags=["shadow-mode"])
api_v1.include_router(metrics_router, tags=["metrics"])
api_v1.include_router(stream_router, tags=["stream"])

# Realtime endpoints mounted at root (not under /api/v1)
realtime_router = APIRouter()
realtime_router.include_router(events_router, tags=["realtime"])

__all__ = ["api_v1", "realtime_router"]
