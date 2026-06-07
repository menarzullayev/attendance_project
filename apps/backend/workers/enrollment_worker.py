"""Enrollment worker — pulls users from Yii2 API and generates face embeddings.

Two modes:
 - Batch (startup + periodic): fetches all users page by page.
 - Single (webhook-triggered): enrolls one user by ID.

Only runs when MASTER_SYNC_ENABLED=true.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import cv2
import httpx
import numpy as np
from loguru import logger

from config.settings import get_settings
from infrastructure.ai_db import (
    get_user_enrollment_state,
    mark_enrollment_failed,
    upsert_user,
)
from infrastructure.yii2 import Yii2HttpClient
from pipeline.placeholder_photo import is_sammu_placeholder_photo
from workers.ai_worker import (
    generate_embedding_for_user,
    pause_for_enrollment,
    resume_after_enrollment,
)

_MAX_ERROR_SAMPLES = 3


def _upsert_from_user(user: Any) -> None:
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
# Batch loop progress logni shovqinsiz chiqarish uchun throttle.
# (Bir xil "enrollment batch progress" loglari juda ko'p bo'lib ketadi.)
_PROGRESS_LOG_THROTTLE_S = 60.0
# Permanent until sammu.uz photo changes (webhook) or URL is updated.
_SKIP_FAILED_REASONS = frozenset({
    "photo_404", "photo_invalid", "no_photo_url", "photo_placeholder",
})


def _failure_reason_from_exc(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
        return "photo_404"
    msg = str(exc)
    if "404" in msg or "user-not-found" in msg:
        return "photo_404"
    if "HTML instead of image" in msg:
        return "photo_invalid"
    return "download_error"


def _decode_photo(photo_bytes: bytes) -> np.ndarray | None:
    nparr = np.frombuffer(photo_bytes, dtype=np.uint8)
    return cv2.imdecode(nparr, cv2.IMREAD_COLOR)


async def _enroll_user_photo(
    client: Yii2HttpClient,
    user_id: int,
    photo_url: str,
) -> bool:
    """Download photo and generate embedding. Returns True on success."""
    try:
        photo_bytes = await client.download_photo(photo_url)
    except Exception as exc:
        mark_enrollment_failed(user_id, _failure_reason_from_exc(exc), log=False)
        raise

    img = _decode_photo(photo_bytes)
    if img is None:
        mark_enrollment_failed(user_id, "photo_invalid", log=False)
        return False

    if is_sammu_placeholder_photo(img, raw_bytes=photo_bytes):
        mark_enrollment_failed(user_id, "photo_placeholder", log=False)
        logger.bind(user_id=user_id).debug(
            "enrollment skipped — sammu.uz default avatar (not a real photo)"
        )
        return False

    ok = await generate_embedding_for_user(user_id, photo_bytes)
    if not ok:
        mark_enrollment_failed(user_id, "face_not_detected", log=False)
    return ok


async def enroll_single_user(user_id: int) -> bool:
    """Fetch one user from Yii2 and generate their embedding. Returns True on success."""
    pause_for_enrollment()
    try:
        return await _enroll_single_user_inner(user_id)
    finally:
        resume_after_enrollment()


async def _enroll_single_user_inner(user_id: int) -> bool:
    client = Yii2HttpClient()
    try:
        user = await client.get_user(user_id)
    except Exception:
        logger.exception("failed to fetch user from Yii2", user_id=user_id)
        return False

    if user is None:
        logger.warning("user not found in Yii2", user_id=user_id)
        return False

    _upsert_from_user(user)

    if not user.photo_url:
        mark_enrollment_failed(user.id, "no_photo_url", log=False)
        logger.debug("user has no photo, skipping embedding", user_id=user.id)
        return False

    state = get_user_enrollment_state(user.id)
    if state and state["enrollment_status"] == "complete" and state["has_embedding"]:
        return True

    try:
        ok = await _enroll_user_photo(client, user.id, user.photo_url)
        logger.bind(user_id=user.id, ok=ok).info("single user enrolled")
        return ok
    except Exception:
        logger.exception("embedding generation failed", user_id=user.id)
        return False


async def _run_batch_enrollment() -> None:
    """Pull all users from Yii2 and upsert with embeddings. Skips users without photos."""
    pause_for_enrollment()
    try:
        await _run_batch_enrollment_inner()
    finally:
        resume_after_enrollment()


async def _run_batch_enrollment_inner() -> None:
    client = Yii2HttpClient()
    enrolled = 0
    skipped_complete = 0
    skipped_failed = 0
    no_photo = 0
    failed = 0
    error_samples: list[dict[str, object]] = []
    last_progress_log_at = 0.0

    logger.info("enrollment batch started")
    try:
        users = await client.list_all_users()
    except Exception:
        logger.exception("failed to list users from Yii2, aborting batch")
        return

    total = len(users)
    logger.info("users fetched from Yii2", total=total)

    for idx, user in enumerate(users, start=1):
        # Faqat ma'lum vaqt oralig'ida progress log chiqarsin (yoki batch yakunida).
        now = time.monotonic()
        if (now - last_progress_log_at >= _PROGRESS_LOG_THROTTLE_S) or (idx == total):
            last_progress_log_at = now
            logger.bind(
                processed=idx,
                total=total,
                enrolled=enrolled,
                failed=failed,
                pending=total - (enrolled + failed),
            ).info("enrollment progress")

        _upsert_from_user(user)

        if not user.photo_url:
            mark_enrollment_failed(user.id, "no_photo_url", log=False)
            no_photo += 1
            continue

        state = get_user_enrollment_state(user.id)
        if state and state["enrollment_status"] == "complete" and state["has_embedding"]:
            skipped_complete += 1
            enrolled += 1
            continue
        if (
            state
            and state["enrollment_status"] == "failed"
            and state.get("enrollment_failure_reason") in _SKIP_FAILED_REASONS
        ):
            skipped_failed += 1
            failed += 1
            continue

        try:
            ok = await _enroll_user_photo(client, user.id, user.photo_url)
            if ok:
                enrolled += 1
            else:
                failed += 1
        except Exception as exc:
            # Outer handler guarantees "pending" never sticks forever.
            # If _enroll_user_photo throws, we still mark the user as failed.
            mark_enrollment_failed(user.id, _failure_reason_from_exc(exc), log=False)
            failed += 1
            if len(error_samples) < _MAX_ERROR_SAMPLES:
                error_samples.append({
                    "user_id": user.id,
                    "reason": _failure_reason_from_exc(exc),
                    "error": str(exc)[:120],
                })

    logger.bind(
        total=total,
        enrolled=enrolled,
        failed=failed,
    ).info("enrollment batch complete")


async def enrollment_worker_loop(shutdown: asyncio.Event) -> None:
    """Run initial enrollment on startup, then repeat every ENROLLMENT_INTERVAL_SECONDS."""
    settings = get_settings()

    if not settings.MASTER_SYNC_ENABLED:
        logger.info("enrollment worker disabled (MASTER_SYNC_ENABLED=false)")
        return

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
