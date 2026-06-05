"""Shared worker heartbeat — written by ai_worker, read by /health endpoint."""

from __future__ import annotations

import time as _time

_ai_worker_last_beat: float = 0.0


def record_ai_heartbeat() -> None:
    global _ai_worker_last_beat  # noqa: PLW0603
    _ai_worker_last_beat = _time.monotonic()


def get_ai_last_beat() -> float:
    return _ai_worker_last_beat
