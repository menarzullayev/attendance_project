"""Shadow Mode use case unit tests."""

from __future__ import annotations

from domain.value_objects import Confidence
from use_cases.shadow_mode import ShadowCandidate, ShadowEventStatus


class TestShadowCandidate:
    def test_high_confidence_auto_confirms(self) -> None:
        c = ShadowCandidate.from_recognition(
            user_id=42,
            full_name="Test",
            confidence=Confidence(0.95),
            camera_id=1,
            snapshot_url=None,
        )
        assert c.status == ShadowEventStatus.AUTO_CONFIRMED

    def test_medium_confidence_pending_review(self) -> None:
        c = ShadowCandidate.from_recognition(
            user_id=42,
            full_name="Test",
            confidence=Confidence(0.70),
            camera_id=1,
            snapshot_url=None,
        )
        assert c.status == ShadowEventStatus.PENDING_REVIEW

    def test_confirm_returns_new_instance(self) -> None:
        c = ShadowCandidate.from_recognition(
            user_id=42,
            full_name="Test",
            confidence=Confidence(0.70),
            camera_id=1,
            snapshot_url=None,
        )
        confirmed = c.confirm()
        assert c.status == ShadowEventStatus.PENDING_REVIEW
        assert confirmed.status == ShadowEventStatus.CONFIRMED
        assert c is not confirmed

    def test_reject_returns_new_instance(self) -> None:
        c = ShadowCandidate.from_recognition(
            user_id=42,
            full_name="Test",
            confidence=Confidence(0.55),
            camera_id=1,
            snapshot_url="https://s.example/snap.jpg",
        )
        rejected = c.reject()
        assert c.status == ShadowEventStatus.PENDING_REVIEW
        assert rejected.status == ShadowEventStatus.REJECTED

    def test_custom_threshold(self) -> None:
        c = ShadowCandidate.from_recognition(
            user_id=42,
            full_name="Test",
            confidence=Confidence(0.85),
            camera_id=1,
            snapshot_url=None,
            auto_confirm_threshold=0.80,
        )
        assert c.status == ShadowEventStatus.AUTO_CONFIRMED
