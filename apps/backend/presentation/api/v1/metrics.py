"""Prometheus metrics endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    generate_latest,
    multiprocess,
)

router = APIRouter()


@router.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    """Expose metrics in Prometheus format."""
    registry = CollectorRegistry()
    try:
        multiprocess.MultiProcessCollector(registry)
    except (ValueError, KeyError):
        from prometheus_client import REGISTRY

        return Response(content=generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
    return Response(content=generate_latest(registry), media_type=CONTENT_TYPE_LATEST)
