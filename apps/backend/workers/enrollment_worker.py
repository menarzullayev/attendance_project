"""Enrollment worker — pulls users from Yii2 API and generates face embeddings.

Two modes:
 - Batch (startup + periodic): fetches all users page by page.
 - Single (webhook-triggered): enrolls one user by ID.

Only runs when MASTER_SYNC_ENABLED=true.
"""

from __future__ import annotations

import asyncio

from loguru import logger

from config.settings import get_settings
from infrastructure.ai_db import upsert_user
from infrastructure.yii2 import Yii2HttpClient
from workers.ai_worker import generate_embedding_for_user

_BATCH_SIZE = 100


async def enroll_single_user(user_id: int) -> bool:
    """Fetch one user from Yii2 and generate their embedding. Returns True on success."""
    client = Yii2HttpClient()
    try:
        user = await client.get_user(user_id)
    except Exception:
        logger.exception("failed to fetch user from Yii2", user_id=user_id)
        return False

    if user is None:
        logger.warning("user not found in Yii2", user_id=user_id)
        return False

    upsert_user({
        "id": user.id,
        "full_name": user.full_name,
        "role": user.role.value,
        "group_id": user.group_id,
        "department_id": user.department_id,
        "faculty_id": user.faculty_id,
        "photo_url": user.photo_url,
        "email": user.email,
        "phone": user.phone,
        "is_active": user.is_active,
    })

    if not user.photo_url:
        logger.debug("user has no photo, skipping embedding", user_id=user.id)
        return False

    try:
        photo_bytes = await client.download_photo(user.photo_url)
        ok = await generate_embedding_for_user(user.id, photo_bytes)
        logger.bind(user_id=user.id, ok=ok).info("single user enrolled")
        return ok
    except Exception:
        logger.exception("embedding generation failed", user_id=user.id)
        return False


async def _run_batch_enrollment() -> None:
    """Pull all users from Yii2 and upsert with embeddings. Skips users without photos."""
    client = Yii2HttpClient()
    enrolled = 0
    skipped = 0

    logger.info("enrollment batch started")
    try:
        users = await client.list_all_users()
    except Exception:
        logger.exception("failed to list users from Yii2, aborting batch")
        return

    logger.info("users fetched from Yii2", total=len(users))

    for user in users:
        upsert_user({
            "id": user.id,
            "full_name": user.full_name,
            "role": user.role.value,
            "group_id": user.group_id,
            "department_id": user.department_id,
            "faculty_id": user.faculty_id,
            "photo_url": user.photo_url,
            "email": user.email,
            "phone": user.phone,
            "is_active": user.is_active,
        })

        if not user.photo_url:
            skipped += 1
            continue

        try:
            photo_bytes = await client.download_photo(user.photo_url)
            ok = await generate_embedding_for_user(user.id, photo_bytes)
            if ok:
                enrolled += 1
            else:
                skipped += 1
        except Exception as exc:
            msg = str(exc)
            if "404" in msg or "user-not-found" in msg:
                skipped += 1  # photo not uploaded for this user
            else:
                logger.warning("enrollment failed for user", user_id=user.id, error=msg[:120])
                skipped += 1

    logger.info("enrollment batch complete", enrolled=enrolled, skipped=skipped)


async def enrollment_worker_loop(shutdown: asyncio.Event) -> None:
    """Run initial enrollment on startup, then repeat every ENROLLMENT_INTERVAL_SECONDS."""
    settings = get_settings()

    if not settings.MASTER_SYNC_ENABLED:
        logger.info("enrollment worker disabled (MASTER_SYNC_ENABLED=false)")
        return

    # Run first batch immediately at startup
    await _run_batch_enrollment()

    interval = settings.ENROLLMENT_INTERVAL_SECONDS
    while not shutdown.is_set():
        try:
            await asyncio.wait_for(shutdown.wait(), timeout=float(interval))
        except asyncio.TimeoutError:
            await _run_batch_enrollment()
        else:
            break

    logger.info("enrollment worker stopped")
