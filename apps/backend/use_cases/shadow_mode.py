"""Shadow Mode use case — Phase 5 validation period.

In shadow mode, AI recognitions are LOGGED but NOT auto-saved as authoritative
events. Admin reviews each one before confirmation. This protects against:
- False positives (wrong person recognized) — embarrassing/legal
- False negatives (missed person) — fixable by manual override

Used only during the 1-week pilot launch before going fully autonomous.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from loguru import logger

from domain.value_objects import Confidence


class ShadowEventStatus(StrEnum):
    """Status of a shadow-mode candidate event."""

    PENDING_REVIEW = "pending_review"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    AUTO_CONFIRMED = "auto_confirmed"  # high confidence, no review needed


@dataclass(frozen=True)
class ShadowCandidate:
    """A face recognition awaiting admin review (Phase 5 only)."""

    id: UUID
    user_id: int
    full_name: str
    confidence: Confidence
    camera_id: int
    snapshot_url: str | None
    detected_at: datetime
    status: ShadowEventStatus

    @classmethod
    def from_recognition(
        cls,
        user_id: int,
        full_name: str,
        confidence: Confidence,
        camera_id: int,
        snapshot_url: str | None,
        auto_confirm_threshold: float = 0.90,
    ) -> ShadowCandidate:
        """Build a shadow candidate; auto-confirm if very high confidence."""
        status = (
            ShadowEventStatus.AUTO_CONFIRMED
            if confidence.value >= auto_confirm_threshold
            else ShadowEventStatus.PENDING_REVIEW
        )
        return cls(
            id=uuid4(),
            user_id=user_id,
            full_name=full_name,
            confidence=confidence,
            camera_id=camera_id,
            snapshot_url=snapshot_url,
            detected_at=datetime.utcnow(),
            status=status,
        )

    def confirm(self) -> ShadowCandidate:
        """Admin confirmed this is a correct match."""
        from dataclasses import replace

        logger.bind(
            user_id=self.user_id,
            confidence=float(self.confidence.value),
        ).info("shadow event confirmed")
        return replace(self, status=ShadowEventStatus.CONFIRMED)

    def reject(self) -> ShadowCandidate:
        """Admin rejected — wrong match (false positive)."""
        from dataclasses import replace

        logger.bind(
            user_id=self.user_id,
            confidence=float(self.confidence.value),
        ).warning("shadow event rejected (false positive)")
        return replace(self, status=ShadowEventStatus.REJECTED)
