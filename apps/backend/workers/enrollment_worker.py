"""Enrollment worker — pulls users from Yii2 API and generates face embeddings.

Runs batch sync at startup and every ENROLLMENT_INTERVAL_SECONDS (default 6h).
Only runs when MASTER_SYNC_ENABLED=true.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import cv2
import httpx
import numpy as np
from loguru import logger

from config.settings import get_settings
from infrastructure.ai_db import (
    delete_app_state,
    get_app_state,
    get_user_embedding,
    get_user_enrollment_state,
    mark_enrollment_failed,
    mark_enrollment_no_photo,
    search_face,
    set_app_state,
    upsert_user,
)
from infrastructure.yii2 import Yii2HttpClient
from pipeline.placeholder_photo import is_sammu_placeholder_photo
from workers.ai_worker import generate_embedding_for_user

_MAX_ERROR_SAMPLES = 3


def _upsert_from_user(user: Any) -> None:
    upsert_user(
        {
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
        }
    )


# Batch loop progress logni shovqinsiz chiqarish uchun throttle.
# (Bir xil "enrollment batch progress" loglari juda ko'p bo'lib ketadi.)
_PROGRESS_LOG_THROTTLE_S = 60.0
# Genuine failures that should be retried next cycle (photo might be fixed).
_RETRY_FAILED_REASONS = frozenset({"download_error"})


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


# Long edge of the cached enrolment photo. Big enough for a human to compare
# faces side by side, small enough that the whole gallery costs a few hundred MB.
_REFERENCE_MAX_SIDE = 400


def reference_photo_dir() -> Path:
    return Path(get_settings().STORAGE_LOCAL_PATH).parent / "reference"


def cache_reference_photo(user_id: int, img: np.ndarray) -> bool:
    """Keep a downscaled copy of the enrolment photo for accuracy review.

    Only the 512-D embedding was ever stored, so a reviewer had nothing to
    compare a capture against — the original lives behind a tokenised sammu.uz
    URL that the dashboard cannot reach offline.
    """
    try:
        root = reference_photo_dir()
        root.mkdir(parents=True, exist_ok=True)
        h, w = img.shape[:2]
        scale = min(1.0, _REFERENCE_MAX_SIDE / float(max(h, w)))
        out = (
            cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
            if scale < 1.0
            else img
        )
        cv2.imwrite(str(root / f"{user_id}.jpg"), out, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return True
    except Exception:
        logger.bind(user_id=user_id).exception("reference photo cache failed")
        return False


async def _enroll_user_photo(
    client: Yii2HttpClient,
    user_id: int,
    photo_url: str,
) -> bool | None:
    """Download photo and generate embedding.

    Returns:
        True  — embedding created (enrolled)
        None  — no usable photo (expected data gap, not a failure)
        False — photo exists but face could not be extracted
    Raises:
        Exception — unexpected download or processing error
    """
    try:
        photo_bytes = await client.download_photo(photo_url)
    except Exception as exc:
        reason = _failure_reason_from_exc(exc)
        if reason == "photo_404":
            mark_enrollment_no_photo(user_id, reason)
            return None
        mark_enrollment_failed(user_id, reason, log=False)
        raise

    img = _decode_photo(photo_bytes)
    if img is None:
        mark_enrollment_no_photo(user_id, "photo_invalid")
        return None

    if is_sammu_placeholder_photo(img, raw_bytes=photo_bytes):
        mark_enrollment_no_photo(user_id, "photo_placeholder")
        logger.bind(user_id=user_id).debug(
            "enrollment skipped — sammu.uz default avatar (not a real photo)"
        )
        return None

    ok = await generate_embedding_for_user(user_id, photo_bytes)
    if not ok:
        mark_enrollment_failed(user_id, "face_not_detected", log=False)
    else:
        cache_reference_photo(user_id, img)
        try:
            check_duplicate_photo(user_id)
        except Exception:  # a diagnostic must never fail an enrolment that succeeded
            logger.bind(user_id=user_id).exception("duplicate-photo check failed")
    return ok


DUP_PREFIX = "photo_dup:"


def check_duplicate_photo(user_id: int) -> list[dict[str, Any]]:
    """Flag an enrolment photo that matches someone else's (RPT-6 14.1).

    Two people with the same photo end up with a top-2 margin of 0, so neither is ever recognised.
    The record (app_state photo_dup:<id>) feeds the bot alert and the dashboard's photo-problem list;
    a later clean enrolment clears it. Recognition itself is not changed.
    """
    emb = get_user_embedding(user_id)
    if emb is None:
        return []
    floor = get_settings().DUPLICATE_PHOTO_SIM
    others = [
        {
            "user_id": int(m["user_id"]),
            "name": m.get("full_name"),
            "sim": round(float(m["similarity"]), 4),
        }
        for m in search_face(emb, threshold=floor, top_k=6)
        if int(m["user_id"]) != user_id
    ]
    key = f"{DUP_PREFIX}{user_id}"
    if not others:
        delete_app_state(key)
        return []
    prev = json.loads(get_app_state(key) or "{}")
    # the bot already reported exactly these people: keep it quiet
    same = {o["user_id"] for o in prev.get("others", [])} == {o["user_id"] for o in others}
    set_app_state(
        key,
        json.dumps(
            {"others": others, "at": time.time(), "notified": bool(prev.get("notified")) and same}
        ),
    )
    logger.bind(user_id=user_id, others=[o["user_id"] for o in others]).warning(
        "enrolment photo duplicates another person's photo"
    )
    return others


async def _run_batch_enrollment() -> None:
    """Pull all users from Yii2 and upsert with embeddings. Skips users without photos."""
    await _run_batch_enrollment_inner()
    set_app_state("last_enrollment_completed_at", str(time.time()))


async def _run_batch_enrollment_inner() -> None:
    client = Yii2HttpClient()
    enrolled = 0
    skipped_complete = 0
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
                no_photo=no_photo,
                failed=failed,
                pending=total - (enrolled + no_photo + failed),
            ).info("enrollment progress")

        _upsert_from_user(user)

        if not user.photo_url:
            mark_enrollment_no_photo(user.id, "no_photo_url")
            no_photo += 1
            continue

        state = get_user_enrollment_state(user.id)
        if state and state["enrollment_status"] == "complete" and state["has_embedding"]:
            skipped_complete += 1
            enrolled += 1
            continue
        if state and state["enrollment_status"] == "no_photo":
            # Already confirmed to have no usable photo — skip until next re-sync.
            no_photo += 1
            continue
        if (
            state
            and state["enrollment_status"] == "failed"
            and state.get("enrollment_failure_reason") not in _RETRY_FAILED_REASONS
        ):
            failed += 1
            continue

        try:
            result = await _enroll_user_photo(client, user.id, user.photo_url)
            if result is True:
                enrolled += 1
            elif result is None:
                no_photo += 1
            else:
                failed += 1
        except Exception as exc:
            # Outer handler: only truly unexpected errors reach here.
            mark_enrollment_failed(user.id, _failure_reason_from_exc(exc), log=False)
            failed += 1
            if len(error_samples) < _MAX_ERROR_SAMPLES:
                error_samples.append(
                    {
                        "user_id": user.id,
                        "reason": _failure_reason_from_exc(exc),
                        "error": str(exc)[:120],
                    }
                )

    logger.bind(
        total=total,
        enrolled=enrolled,
        no_photo=no_photo,
        failed=failed,
    ).info("enrollment batch complete")


async def enrollment_worker_loop(shutdown: asyncio.Event) -> None:
    """Run initial enrollment on startup, then repeat every ENROLLMENT_INTERVAL_SECONDS."""
    settings = get_settings()

    if not settings.MASTER_SYNC_ENABLED:
        logger.info("enrollment worker disabled (MASTER_SYNC_ENABLED=false)")
        return

    last_run_str = get_app_state("last_enrollment_completed_at")
    if last_run_str and (time.time() - float(last_run_str)) < settings.ENROLLMENT_INTERVAL_SECONDS:
        elapsed = int(time.time() - float(last_run_str))
        logger.info(
            "enrollment startup skip — batch completed recently",
            elapsed_s=elapsed,
            next_in_s=int(settings.ENROLLMENT_INTERVAL_SECONDS - elapsed),
        )
    else:
        await _run_batch_enrollment()

    interval = settings.ENROLLMENT_INTERVAL_SECONDS
    while not shutdown.is_set():
        try:
            await asyncio.wait_for(shutdown.wait(), timeout=float(interval))
        except TimeoutError:
            await _run_batch_enrollment()
        else:
            break

    logger.info("enrollment worker stopped")
