"""Prometheus metrics endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    multiprocess,
)

router = APIRouter()


# ─── Application metrics ───
recognition_total = Counter(
    "sas_recognitions_total",
    "Total face recognitions",
    labelnames=["camera_id", "role"],
)

recognition_latency = Histogram(
    "sas_recognition_latency_seconds",
    "Recognition pipeline latency",
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
)

sync_queue_size = Gauge(
    "sas_sync_queue_pending",
    "Pending events in sync outbox",
)

api_requests_total = Counter(
    "sas_api_requests_total",
    "Total HTTP requests",
    labelnames=["method", "path", "status"],
)

active_cameras = Gauge(
    "sas_cameras_active",
    "Number of active cameras",
)


@router.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    """Expose metrics in Prometheus format."""
    registry = CollectorRegistry()
    try:
        multiprocess.MultiProcessCollector(registry)
    except (ValueError, KeyError):
        # Not in multiprocess mode — use default
        from prometheus_client import REGISTRY

        return Response(content=generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
    return Response(content=generate_latest(registry), media_type=CONTENT_TYPE_LATEST)
