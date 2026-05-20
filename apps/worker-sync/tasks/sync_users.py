"""Sync users from Yii2 (full reconciliation + per-user)."""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from loguru import logger

from celery_app import celery_app
from infrastructure.db_access import upsert_user


YII2_API_BASE_URL = os.getenv("YII2_API_BASE_URL", "http://localhost:9999/api/v1")
YII2_API_TOKEN = os.getenv("YII2_API_TOKEN", "")
SNAPSHOT_DIR = Path(os.getenv("STORAGE_LOCAL_PATH", "/var/storage/sas")) / "snapshots"
SNAPSHOT_RETENTION_DAYS = int(os.getenv("SNAPSHOT_RETENTION_DAYS", "30"))


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=YII2_API_BASE_URL,
        headers={"Authorization": f"Bearer {YII2_API_TOKEN}"},
        timeout=30.0,
    )


@celery_app.task(name="tasks.sync_users.full_reconciliation", bind=True, max_retries=2)
def full_reconciliation(self) -> dict:  # noqa: ANN001
    """Daily full sync — fetch all users from Yii2, upsert locally.

    Runs at 03:00 UTC daily (per celery beat schedule).
    """
    logger.info("starting daily Yii2 reconciliation")
    synced = 0
    offset = 0
    limit = 100

    try:
        with _client() as client:
            while True:
                response = client.get(
                    "/users", params={"limit": limit, "offset": offset}
                )
                response.raise_for_status()
                data = response.json()

                items = data.get("items", [])
                for user in items:
                    upsert_user(user)
                    synced += 1

                pagination = data.get("pagination", {})
                if not pagination.get("has_next"):
                    break
                offset += limit

        logger.bind(synced=synced).info("reconciliation complete")
        return {"synced": synced}

    except Exception as exc:
        logger.exception("reconciliation failed")
        raise self.retry(exc=exc, countdown=600) from exc


@celery_app.task(name="tasks.sync_users.fetch_single_user", bind=True, max_retries=3)
def fetch_single_user(self, user_id: int) -> dict:  # noqa: ANN001
    """Fetch single user from Yii2 (webhook-triggered)."""
    logger.bind(user_id=user_id).info("fetching user from Yii2")

    try:
        with _client() as client:
            response = client.get(f"/users/{user_id}")
            if response.status_code == 404:
                logger.bind(user_id=user_id).warning("user not in Yii2")
                return {"user_id": user_id, "ok": False, "reason": "not_found"}
            response.raise_for_status()
            data = response.json()

        upsert_user(data)

        # If photo provided, enqueue embedding generation
        photo_url = data.get("photo_url")
        if photo_url:
            celery_app.send_task(
                "tasks.embed_user.generate_from_url",
                kwargs={"user_id": user_id, "photo_url": photo_url},
                queue="ai_gpu",
            )

        return {"user_id": user_id, "ok": True}

    except Exception as exc:
        logger.exception("fetch_single_user failed")
        raise self.retry(exc=exc, countdown=30) from exc


@celery_app.task(name="tasks.sync_users.cleanup_snapshots", bind=True)
def cleanup_snapshots(self) -> dict:  # noqa: ANN001
    """Delete snapshots older than retention period."""
    cutoff = datetime.utcnow() - timedelta(days=SNAPSHOT_RETENTION_DAYS)
    deleted = 0
    total_size = 0

    if not SNAPSHOT_DIR.exists():
        return {"deleted": 0, "freed_bytes": 0}

    for path in SNAPSHOT_DIR.rglob("*.jpg"):
        try:
            mtime = datetime.fromtimestamp(path.stat().st_mtime)
            if mtime < cutoff:
                size = path.stat().st_size
                path.unlink()
                deleted += 1
                total_size += size
        except OSError:
            continue

    # Cleanup empty date directories
    for dir_path in SNAPSHOT_DIR.iterdir():
        if dir_path.is_dir():
            try:
                next(dir_path.rglob("*"))
            except StopIteration:
                # Empty
                try:
                    dir_path.rmdir()
                except OSError:
                    pass

    logger.bind(
        deleted=deleted,
        freed_mb=round(total_size / 1024 / 1024, 2),
    ).info("cleanup snapshots complete")
    return {"deleted": deleted, "freed_bytes": total_size}
