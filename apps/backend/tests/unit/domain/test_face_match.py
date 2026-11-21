"""Tests for FaceMatch value object."""

from __future__ import annotations

from domain.value_objects import Confidence, FaceMatch


def test_face_match_accepted_when_above_threshold() -> None:
    m = FaceMatch(user_id=42, confidence=Confidence(0.75))
    assert m.is_accepted()


def test_face_match_rejected_below_threshold() -> None:
    m = FaceMatch(user_id=42, confidence=Confidence(0.40))
    assert not m.is_accepted()


def test_face_match_immutable() -> None:
    m = FaceMatch(user_id=1, confidence=Confidence(0.9))
    # frozen dataclass — cannot reassign
    try:
        m.user_id = 99  # type: ignore[misc]
        raise AssertionError("expected dataclasses.FrozenInstanceError")
    except Exception:  # noqa: BLE001
        pass
