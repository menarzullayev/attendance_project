"""Domain exceptions — business rule violations."""

from __future__ import annotations


class DomainError(Exception):
    """Base exception for all domain-level errors."""
