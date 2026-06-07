"""Prometheus HTTP request counter middleware."""

from __future__ import annotations

from typing import Awaitable, Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from infrastructure.metrics import api_requests_total


class PrometheusMiddleware(BaseHTTPMiddleware):
    """Increment api_requests_total for each HTTP response."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        route = request.scope.get("route")
        path = route.path if route is not None else "unmatched"
        api_requests_total.labels(
            method=request.method,
            path=path,
            status=str(response.status_code),
        ).inc()
        return response
