"""Unit tests — AI worker heartbeat tracker."""

from __future__ import annotations

import time

import workers.heartbeat as hb


def test_initial_beat_is_zero() -> None:
    original = hb._ai_worker_last_beat
    hb._ai_worker_last_beat = 0.0
    assert hb.get_ai_last_beat() == 0.0
    hb._ai_worker_last_beat = original


def test_record_and_read() -> None:
    original = hb._ai_worker_last_beat
    hb._ai_worker_last_beat = 0.0
    before = time.monotonic()
    hb.record_ai_heartbeat()
    after = time.monotonic()
    beat = hb.get_ai_last_beat()
    assert before <= beat <= after
    hb._ai_worker_last_beat = original
