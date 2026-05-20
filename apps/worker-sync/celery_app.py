"""Celery app for sync workers (I/O bound, high concurrency)."""

from __future__ import annotations

import os

from celery import Celery
from celery.schedules import crontab


REDIS_URL = f"redis://{os.getenv('REDIS_HOST', 'localhost')}:{os.getenv('REDIS_PORT', '6379')}/0"

celery_app = Celery(
    "sas-worker-sync",
    broker=REDIS_URL,
    backend=REDIS_URL,
    include=["tasks.push_events", "tasks.sync_users"],
)

celery_app.conf.update(
    task_default_queue="sync",
    task_routes={
        "tasks.push_events.*": {"queue": "sync"},
        "tasks.sync_users.*": {"queue": "sync"},
        "tasks.notify.*": {"queue": "notifications"},
    },
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=4,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "ship-events-every-minute": {
            "task": "tasks.push_events.ship_pending",
            "schedule": 60.0,
        },
        "daily-yii2-reconciliation": {
            "task": "tasks.sync_users.full_reconciliation",
            "schedule": crontab(hour=3, minute=0),
        },
        "cleanup-old-snapshots": {
            "task": "tasks.sync_users.cleanup_snapshots",
            "schedule": crontab(hour=4, minute=0),
        },
    },
)
