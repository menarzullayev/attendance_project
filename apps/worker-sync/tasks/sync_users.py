"""Sync users from Yii2 (full reconciliation + per-user)."""

from __future__ import annotations

import os

from loguru import logger

from celery_app import celery_app


YII2_API_BASE_URL = os.getenv("YII2_API_BASE_URL", "http://localhost:9999/api/v1")


@celery_app.task(name="tasks.sync_users.full_reconciliation", bind=True, max_retries=2)
def full_reconciliation(self) -> dict:  # noqa: ANN001
    """Daily full sync — fetch all users from Yii2, upsert locally.

    Runs at 03:00 UTC daily (per celery beat schedule).
    """
    logger.info("starting daily Yii2 reconciliation")
    # Phase 1: full implementation
    return {"status": "skeleton", "phase": "1"}


@celery_app.task(name="tasks.sync_users.fetch_single_user", bind=True, max_retries=3)
def fetch_single_user(self, user_id: int) -> dict:  # noqa: ANN001
    """Fetch single user from Yii2 (webhook-triggered)."""
    logger.bind(user_id=user_id).info("fetching user from Yii2")
    return {"user_id": user_id, "status": "skeleton"}


@celery_app.task(name="tasks.sync_users.cleanup_snapshots", bind=True)
def cleanup_snapshots(self) -> dict:  # noqa: ANN001
    """Delete snapshots older than retention period."""
    retention_days = int(os.getenv("SNAPSHOT_RETENTION_DAYS", "30"))
    logger.bind(retention_days=retention_days).info("cleaning old snapshots")
    return {"status": "skeleton"}
