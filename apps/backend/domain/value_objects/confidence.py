"""Confidence value object: 0.0 - 1.0 with validation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Confidence:
    """AI matching confidence score (0.0-1.0)."""

    value: float

    HIGH_THRESHOLD: float = 0.65
    LOW_THRESHOLD: float = 0.50

    def __post_init__(self) -> None:
        if not 0.0 <= self.value <= 1.0:
            raise ValueError(f"Confidence must be in [0.0, 1.0], got {self.value}")

    def is_high(self) -> bool:
        """High confidence — auto-accept."""
        return self.value >= self.HIGH_THRESHOLD

    def is_low(self) -> bool:
        """Low confidence — reject."""
        return self.value < self.LOW_THRESHOLD

    def is_medium(self) -> bool:
        """Medium confidence — may require review."""
        return self.LOW_THRESHOLD <= self.value < self.HIGH_THRESHOLD

    def __str__(self) -> str:
        return f"{self.value:.2%}"
