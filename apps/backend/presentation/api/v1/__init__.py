"""API v1 routers."""

from __future__ import annotations

from fastapi import APIRouter

from .attendance import router as attendance_router
from .auth import router as auth_router
from .health import router as health_router
from .users import router as users_router

api_v1 = APIRouter(prefix="/api/v1")
api_v1.include_router(health_router, tags=["health"])
api_v1.include_router(auth_router, prefix="/auth", tags=["auth"])
api_v1.include_router(users_router, prefix="/users", tags=["users"])
api_v1.include_router(attendance_router, prefix="/attendance", tags=["attendance"])

__all__ = ["api_v1"]
