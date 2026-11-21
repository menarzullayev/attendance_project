"""RecognitionEvent entity — immutable event log entry (Event Sourcing)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from .user import Role
from ..value_objects import Confidence


class SyncStatus(StrEnum):
    """Status of event sync to master (sammu.uz)."""

    PENDING = "pending"
    SYNCED = "synced"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class RecognitionEvent:
    """A single face recognition event (immutable, append-only)."""

    user_id: int
    full_name: str  # snapshot copy (drift-tolerant)
    role: Role
    confidence: Confidence
    camera_id: int
    snapshot_url: str | None = None
    embedding_id: UUID | None = None
    id: UUID = field(default_factory=uuid4)
    seen_at: datetime = field(default_factory=datetime.utcnow)
    status: SyncStatus = SyncStatus.PENDING

    def is_low_confidence(self) -> bool:
        return self.confidence.is_low()

    def is_high_confidence(self) -> bool:
        return self.confidence.is_high()

    def with_status(self, status: SyncStatus) -> RecognitionEvent:
        """Return a copy with new status (frozen dataclass support)."""
        from dataclasses import replace

        return replace(self, status=status)
