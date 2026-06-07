"""Prometheus application metrics (shared across workers and API)."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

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
