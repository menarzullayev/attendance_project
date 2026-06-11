"""ONNX Runtime / InsightFace settings from .env (AI_DEVICE, AI_PROVIDERS)."""

from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def _cuda_available() -> bool:
    import onnxruntime as ort

    return "CUDAExecutionProvider" in ort.get_available_providers()


def onnx_providers() -> list[str]:
    """Execution providers for ONNX Runtime sessions."""
    from config.settings import get_settings

    device = get_settings().AI_DEVICE
    if device == "cpu":
        return ["CPUExecutionProvider"]
    if device == "auto":
        if _cuda_available():
            return ["CUDAExecutionProvider", "CPUExecutionProvider"]
        return ["CPUExecutionProvider"]
    # device == "cuda" — explicit override, respect AI_PROVIDERS
    raw = get_settings().AI_PROVIDERS.strip()
    if not raw:
        return ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return [p.strip() for p in raw.split(",") if p.strip()]


def insightface_ctx_id() -> int:
    """InsightFace ctx_id: 0 = GPU, -1 = CPU."""
    from config.settings import get_settings

    device = get_settings().AI_DEVICE
    if device == "cpu":
        return -1
    if device == "auto":
        return 0 if _cuda_available() else -1
    return 0  # cuda
