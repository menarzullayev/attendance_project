"""API v1 router."""

from __future__ import annotations

from fastapi import APIRouter

from config.settings import get_settings

from .attendance import router as attendance_router
from .health import router as health_router
from .stream import router as stream_router
from .users import router as users_router

api_v1 = APIRouter(prefix=get_settings().API_PREFIX)
api_v1.include_router(health_router, tags=["health"])
api_v1.include_router(users_router, prefix="/users", tags=["users"])
api_v1.include_router(attendance_router, prefix="/attendance", tags=["attendance"])
api_v1.include_router(stream_router, tags=["stream"])

__all__ = ["api_v1"]
