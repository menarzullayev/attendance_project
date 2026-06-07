"""ONNX Runtime / InsightFace settings from .env (AI_DEVICE, AI_PROVIDERS)."""

from __future__ import annotations


def onnx_providers() -> list[str]:
    """Execution providers for ONNX Runtime sessions."""
    from config.settings import get_settings

    settings = get_settings()
    if settings.AI_DEVICE == "cpu":
        return ["CPUExecutionProvider"]
    raw = settings.AI_PROVIDERS.strip()
    if not raw:
        return ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return [p.strip() for p in raw.split(",") if p.strip()]


def insightface_ctx_id() -> int:
    """InsightFace ctx_id: 0 = GPU, -1 = CPU."""
    from config.settings import get_settings

    return 0 if get_settings().AI_DEVICE == "cuda" else -1
