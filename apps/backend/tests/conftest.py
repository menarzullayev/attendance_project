"""Pytest fixtures and configuration."""

from __future__ import annotations

import os

# Force test env
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("DB_NAME", "sas_test")
os.environ.setdefault("DEBUG", "true")
