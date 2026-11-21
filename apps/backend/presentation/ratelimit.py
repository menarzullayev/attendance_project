"""Shared slowapi limiter (importable by main + routers to avoid cycles)."""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
