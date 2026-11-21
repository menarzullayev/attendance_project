"""Celery application for AI worker."""

from __future__ import annotations

import os

from celery import Celery
from loguru import logger


REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}"


celery_app = Celery(
    "sas-worker-ai",
    broker=REDIS_URL,
    backend=REDIS_URL,
    include=["tasks.recognize", "tasks.embed_user"],
)

celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_track_started=True,
    task_default_queue="ai_gpu",
    task_routes={
        "tasks.recognize.*": {"queue": "ai_gpu"},
        "tasks.embed_user.*": {"queue": "ai_gpu"},
    },
    worker_prefetch_multiplier=1,  # 1 task at a time per worker (GPU)
    worker_max_tasks_per_child=100,  # restart worker periodically to free GPU mem
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    enable_utc=True,
)

logger.bind(broker=REDIS_URL).info("Celery AI worker app configured")
