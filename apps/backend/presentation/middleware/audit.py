"""Audit log middleware — records mutations to audit_log table."""

from __future__ import annotations

import json
from typing import Awaitable, Callable

from fastapi import Request, Response
from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware

from infrastructure.db import AuditLogModel, session_scope


AUDITED_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Don't audit these paths (high-volume / sensitive)
SKIP_PATHS = {"/api/v1/health", "/api/v1/ready", "/api/v1/metrics", "/api/v1/auth/login"}


class AuditMiddleware(BaseHTTPMiddleware):
    """Log mutating requests to audit_log."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Only audit mutations
        if request.method not in AUDITED_METHODS:
            return await call_next(request)
        if request.url.path in SKIP_PATHS:
            return await call_next(request)

        response = await call_next(request)

        # Only audit successful mutations (2xx)
        if not (200 <= response.status_code < 300):
            return response

        try:
            # Get user from auth state (set by auth middleware)
            actor_id = getattr(request.state, "user_id", None)
            actor_email = getattr(request.state, "user_email", None)

            entry = AuditLogModel(
                actor_id=actor_id,
                actor_email=actor_email,
                action=f"{request.method} {request.url.path}",
                resource=request.url.path,
                ip_address=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
                payload=json.dumps(dict(request.query_params)) if request.query_params else None,
            )
            async with session_scope() as session:
                session.add(entry)
        except Exception:
            logger.exception("audit log failed (non-blocking)")

        return response
