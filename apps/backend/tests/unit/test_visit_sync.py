"""Unit tests — Yii2 visit-api form building."""

from __future__ import annotations

from infrastructure.yii2.visit_sync import (
    build_visit_form,
    build_visit_form_from_payload,
    seen_at_to_timestamp,
)


def test_seen_at_iso_string() -> None:
    ts = seen_at_to_timestamp("2026-06-06T10:00:00Z")
    assert ts > 0


def test_build_visit_form_defaults() -> None:
    form = build_visit_form(sammu_user_id=42, camera_id=2, confidence=0.91)
    assert form["user_id"] == "42"
    assert form["camera_id"] == "2"
    assert form["threshold"] == "0.9100"
    assert "time" in form
    assert "type" in form


def test_build_visit_form_from_payload() -> None:
    form = build_visit_form_from_payload(
        {
            "sammu_user_id": 99,
            "seen_at": "2026-06-06T12:00:00+00:00",
            "camera_id": 3,
            "confidence": 0.75,
        }
    )
    assert form["user_id"] == "99"
    assert form["camera_id"] == "3"
    assert form["threshold"] == "0.7500"


def test_seen_at_to_timestamp_invalid_iso_returns_zero() -> None:
    assert seen_at_to_timestamp("not-a-valid-date") == 0


def test_seen_at_to_timestamp_none_returns_now() -> None:
    import time

    ts = seen_at_to_timestamp(None)
    assert abs(ts - int(time.time())) < 5


def test_seen_at_to_timestamp_numeric() -> None:
    assert seen_at_to_timestamp(1700000000) == 1700000000
    assert seen_at_to_timestamp(1700000000.5) == 1700000000
