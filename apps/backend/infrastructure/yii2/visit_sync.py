"""Shared visit-api form building and HTTP push for sammu.uz Yii2."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx


def visit_api_params(token: str) -> dict[str, str]:
    return {"type": "visit-api", "token": token}


def seen_at_to_timestamp(seen_at: str | int | float | None) -> int:
    if seen_at is None:
        return int(datetime.now(UTC).timestamp())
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
    ts = seen_at_to_timestamp(seen_at)
    # visit_type defaults to camera_id (1=kirish, 2=chiqish — same convention).
    vtype = visit_type if visit_type is not None else int(camera_id)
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
) -> tuple[bool, str, int, int | None]:
    """Returns (ok, error_msg, http_status, visit_id)."""
    headers = {"X-Idempotency-Key": idempotency_key} if idempotency_key else {}
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.post(url, params=params, data=form, headers=headers)
    except httpx.RequestError as exc:
        return False, f"network: {exc}", 0, None
    if response.status_code < 400:
        try:
            visit_id = int(response.json().get("visit_id") or 0) or None
        except Exception:
            visit_id = None
        return True, "", response.status_code, visit_id
    return False, f"HTTP {response.status_code}: {response.text[:200]}", response.status_code, None


async def push_photo_async(
    *,
    url: str,
    token: str,
    visit_id: int,
    camera_id: int,
    photo_path: Path,
    timeout: float = 30.0,
) -> tuple[bool, str]:
    """Upload snapshot to sammu.uz visit-photo API. Returns (ok, photo_url_or_error)."""
    params = {"type": "visit-photo", "token": token}
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            with open(photo_path, "rb") as fh:  # noqa: ASYNC230  (small file, brief read)
                files = {"photo": (photo_path.name, fh, "image/jpeg")}
                data = {"visit_id": str(visit_id), "camera_id": str(camera_id)}
                response = await client.post(url, params=params, data=data, files=files)
    except httpx.RequestError as exc:
        return False, f"network: {exc}"
    if response.status_code < 400:
        try:
            photo_url = str(response.json().get("photo_url", ""))
        except Exception:
            photo_url = ""
        return True, photo_url
    return False, f"HTTP {response.status_code}: {response.text[:200]}"
