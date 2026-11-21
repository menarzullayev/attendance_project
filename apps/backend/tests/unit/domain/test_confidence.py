"""Tests for Confidence value object."""

from __future__ import annotations

import pytest

from domain.value_objects import Confidence


class TestConfidence:
    """Confidence VO behavior."""

    def test_creates_with_valid_value(self) -> None:
        c = Confidence(0.8)
        assert c.value == 0.8

    def test_rejects_negative(self) -> None:
        with pytest.raises(ValueError):
            Confidence(-0.1)

    def test_rejects_above_one(self) -> None:
        with pytest.raises(ValueError):
            Confidence(1.5)

    def test_accepts_boundary_zero(self) -> None:
        assert Confidence(0.0).value == 0.0

    def test_accepts_boundary_one(self) -> None:
        assert Confidence(1.0).value == 1.0

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (0.0, False),
            (0.49, False),
            (0.5, False),
            (0.64, False),
            (0.65, True),
            (0.99, True),
            (1.0, True),
        ],
    )
    def test_is_high(self, value: float, expected: bool) -> None:
        assert Confidence(value).is_high() is expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (0.0, True),
            (0.49, True),
            (0.5, False),
            (0.99, False),
        ],
    )
    def test_is_low(self, value: float, expected: bool) -> None:
        assert Confidence(value).is_low() is expected

    def test_is_medium(self) -> None:
        assert Confidence(0.55).is_medium()
        assert not Confidence(0.3).is_medium()
        assert not Confidence(0.9).is_medium()

    def test_str_representation(self) -> None:
        assert str(Confidence(0.87)) == "87.00%"

    def test_immutable(self) -> None:
        c = Confidence(0.5)
        with pytest.raises(AttributeError):
            c.value = 0.9  # type: ignore[misc]
