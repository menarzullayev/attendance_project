"""Internal endpoints — Alertmanager webhook, internal automation.

Restricted by Nginx (allow 127.0.0.1, 10.0.0.0/8 only).
"""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter, status
from loguru import logger
from pydantic import BaseModel

from config.settings import get_settings

router = APIRouter()


class Alert(BaseModel):
    status: str  # firing | resolved
    labels: dict[str, str] = {}
    annotations: dict[str, str] = {}
    startsAt: str | None = None
    endsAt: str | None = None


class AlertmanagerWebhook(BaseModel):
    version: str = "4"
    groupKey: str = ""
    status: str = "firing"
    receiver: str = "default"
    groupLabels: dict[str, str] = {}
    commonLabels: dict[str, str] = {}
    commonAnnotations: dict[str, str] = {}
    externalURL: str = ""
    alerts: list[Alert] = []


@router.post("/alerts", status_code=status.HTTP_204_NO_CONTENT)
async def receive_alerts(payload: AlertmanagerWebhook) -> None:
    """Receive alerts from Alertmanager, forward to Telegram (if configured).

    Per RUNBOOK.md: P0/P1 → Telegram, P2/P3 → log only.
    """
    settings = get_settings()
    telegram_token = (
        getattr(settings, "TELEGRAM_BOT_TOKEN", None)
        or _env("TELEGRAM_BOT_TOKEN")
    )
    telegram_chat = (
        getattr(settings, "TELEGRAM_CHAT_ID", None)
        or _env("TELEGRAM_CHAT_ID")
    )

    for alert in payload.alerts:
        severity = alert.labels.get("severity", "info")
        summary = alert.annotations.get("summary", alert.labels.get("alertname", "?"))
        description = alert.annotations.get("description", "")

        logger.bind(
            severity=severity,
            status=alert.status,
            alert=alert.labels.get("alertname", "?"),
        ).warning(f"Alert: {summary}")

        if telegram_token and telegram_chat and severity in ("critical", "warning"):
            await _send_telegram(
                token=telegram_token,
                chat_id=telegram_chat,
                text=_format_alert(alert, summary, description),
            )


def _env(name: str) -> str | None:
    import os

    val = os.getenv(name, "").strip()
    return val or None


def _format_alert(alert: Alert, summary: str, description: str) -> str:
    emoji = "🔥" if alert.status == "firing" else "✅"
    severity = alert.labels.get("severity", "info").upper()
    return (
        f"{emoji} *[{severity}] {summary}*\n"
        f"{description}\n"
        f"Status: `{alert.status}`\n"
        f"Started: `{alert.startsAt}`"
    )


async def _send_telegram(token: str, chat_id: str, text: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(
                url,
                json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
            )
    except Exception:
        logger.exception("Telegram alert dispatch failed")
