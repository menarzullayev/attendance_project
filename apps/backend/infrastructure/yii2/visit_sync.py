"""Shared visit-api form building and HTTP push for sammu.uz Yii2."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

from config.settings import get_settings


def visit_api_params(token: str) -> dict[str, str]:
    return {"type": "visit-api", "token": token}


def seen_at_to_timestamp(seen_at: str | int | float | None) -> int:
    if seen_at is None:
        return int(datetime.now(timezone.utc).timestamp())
    if isinstance(seen_at, str):
        try:
            dt = datetime.fromisoformat(seen_at.replace("Z", "+00:00"))
            return int(dt.timestamp())
        except ValueError:
            return 0
    return int(seen_at)


def build_visit_form(
    *,
    sammu_user_id: int | str | None,
    camera_id: int | str = 1,
    seen_at: str | int | float | None = None,
    visit_type: int | None = None,
    confidence: float | None = None,
) -> dict[str, str]:
    settings = get_settings()
    ts = seen_at_to_timestamp(seen_at)
    vtype = visit_type if visit_type is not None else settings.SYNC_DEFAULT_VISIT_TYPE
    threshold = float(confidence or 0.0)
    return {
        "user_id": str(sammu_user_id),
        "camera_id": str(camera_id),
        "type": str(vtype),
        "threshold": f"{threshold:.4f}",
        "time": str(ts),
    }


def build_visit_form_from_payload(payload: dict[str, Any]) -> dict[str, str]:
    sammu_user_id = payload.get("sammu_user_id") or payload.get("user_id")
    raw_vt = payload.get("visit_type")
    visit_type = int(raw_vt) if raw_vt is not None else None
    return build_visit_form(
        sammu_user_id=sammu_user_id,
        camera_id=payload.get("camera_id", 1),
        seen_at=payload.get("seen_at"),
        visit_type=visit_type,
        confidence=payload.get("confidence"),
    )


def push_visit_sync(
    client: httpx.Client,
    *,
    url: str,
    params: dict[str, str],
    form: dict[str, str],
    idempotency_key: str = "",
) -> tuple[bool, str, int]:
    headers = {"X-Idempotency-Key": idempotency_key} if idempotency_key else {}
    try:
        response = client.post(url, params=params, data=form, headers=headers)
    except httpx.RequestError as exc:
        return False, f"network: {exc}", 0
    if response.status_code < 400:
        return True, "", response.status_code
    return False, f"HTTP {response.status_code}: {response.text[:200]}", response.status_code


async def push_visit_async(
    *,
    url: str,
    params: dict[str, str],
    form: dict[str, str],
    idempotency_key: str = "",
    timeout: float = 10.0,
) -> tuple[bool, str, int]:
    headers = {"X-Idempotency-Key": idempotency_key} if idempotency_key else {}
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.post(url, params=params, data=form, headers=headers)
    except httpx.RequestError as exc:
        return False, f"network: {exc}", 0
    if response.status_code < 400:
        return True, "", response.status_code
    return False, f"HTTP {response.status_code}: {response.text[:200]}", response.status_code
