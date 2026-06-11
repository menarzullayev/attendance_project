"""Unit tests — placeholder_photo.py, onnx_config.py, model_paths.py."""

from __future__ import annotations

import os
from unittest.mock import patch

import numpy as np
import pytest

try:
    import cv2

    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False


# ── placeholder_photo.py ──────────────────────────────────────────────────────


@pytest.mark.skipif(not HAS_CV2, reason="opencv not installed")
class TestPlaceholderPhoto:
    def test_none_image_returns_false(self) -> None:
        """Line 26: return False when image is None."""
        from pipeline.placeholder_photo import is_sammu_placeholder_photo

        assert is_sammu_placeholder_photo(None) is False

    def test_empty_array_returns_false(self) -> None:
        """Line 26: return False when image.size == 0."""
        from pipeline.placeholder_photo import is_sammu_placeholder_photo

        empty = np.array([], dtype=np.uint8).reshape(0, 0, 3)
        assert is_sammu_placeholder_photo(empty) is False

    def test_raw_bytes_exact_size_returns_true(self) -> None:
        """Line 29: return True when raw_bytes length == _SAMMU_PLACEHOLDER_BYTE_SIZE."""
        from pipeline.placeholder_photo import (
            _SAMMU_PLACEHOLDER_BYTE_SIZE,
            is_sammu_placeholder_photo,
        )

        img = np.zeros((400, 400, 3), dtype=np.uint8)
        fake_bytes = b"\x00" * _SAMMU_PLACEHOLDER_BYTE_SIZE
        assert is_sammu_placeholder_photo(img, raw_bytes=fake_bytes) is True

    def test_wrong_size_image_returns_false(self) -> None:
        from pipeline.placeholder_photo import is_sammu_placeholder_photo

        img = np.zeros((100, 100, 3), dtype=np.uint8)
        assert is_sammu_placeholder_photo(img) is False


# ── onnx_config.py ────────────────────────────────────────────────────────────


class TestOnnxConfig:
    def test_cpu_device_returns_cpu_provider(self, monkeypatch) -> None:
        monkeypatch.setenv("AI_DEVICE", "cpu")
        from config.settings import get_settings

        get_settings.cache_clear()
        from pipeline.onnx_config import onnx_providers

        providers = onnx_providers()
        assert providers == ["CPUExecutionProvider"]
        get_settings.cache_clear()

    def test_cuda_device_empty_providers_returns_cuda_and_cpu(self, monkeypatch) -> None:
        """Line 15: return CUDA+CPU when AI_DEVICE != cpu and AI_PROVIDERS empty."""
        monkeypatch.setenv("AI_DEVICE", "cuda")
        monkeypatch.setenv("AI_PROVIDERS", "")
        from config.settings import get_settings

        get_settings.cache_clear()
        from pipeline.onnx_config import onnx_providers

        providers = onnx_providers()
        assert "CUDAExecutionProvider" in providers
        assert "CPUExecutionProvider" in providers
        get_settings.cache_clear()

    def test_explicit_providers_returned(self, monkeypatch) -> None:
        monkeypatch.setenv("AI_DEVICE", "cuda")
        monkeypatch.setenv("AI_PROVIDERS", "TensorrtExecutionProvider,CPUExecutionProvider")
        from config.settings import get_settings

        get_settings.cache_clear()
        from pipeline.onnx_config import onnx_providers

        providers = onnx_providers()
        assert "TensorrtExecutionProvider" in providers
        get_settings.cache_clear()

    def test_cpu_ctx_id(self, monkeypatch) -> None:
        monkeypatch.setenv("AI_DEVICE", "cpu")
        from config.settings import get_settings

        get_settings.cache_clear()
        from pipeline.onnx_config import insightface_ctx_id

        assert insightface_ctx_id() == -1
        get_settings.cache_clear()

    def test_auto_no_cuda_uses_cpu(self, monkeypatch) -> None:
        monkeypatch.setenv("AI_DEVICE", "auto")
        from config.settings import get_settings

        get_settings.cache_clear()
        import pipeline.onnx_config as oc

        with patch.object(oc, "_cuda_available", return_value=False):
            assert oc.onnx_providers() == ["CPUExecutionProvider"]
            assert oc.insightface_ctx_id() == -1
        get_settings.cache_clear()

    def test_auto_with_cuda_uses_cuda(self, monkeypatch) -> None:
        monkeypatch.setenv("AI_DEVICE", "auto")
        from config.settings import get_settings

        get_settings.cache_clear()
        import pipeline.onnx_config as oc

        with patch.object(oc, "_cuda_available", return_value=True):
            providers = oc.onnx_providers()
            assert "CUDAExecutionProvider" in providers
            assert "CPUExecutionProvider" in providers
            assert oc.insightface_ctx_id() == 0
        get_settings.cache_clear()


# ── model_paths.py ────────────────────────────────────────────────────────────


class TestModelPaths:
    def test_attendance_home_from_env(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setenv("ATTENDANCE_HOME", str(tmp_path))
        from pipeline.model_paths import attendance_home

        assert attendance_home() == tmp_path.resolve()

    def test_attendance_home_default_fallback(self, monkeypatch) -> None:
        """Line 15: return Path(__file__).resolve().parents[3] when no env var."""
        monkeypatch.delenv("ATTENDANCE_HOME", raising=False)
        from pipeline.model_paths import attendance_home

        result = attendance_home()
        assert result.is_absolute()
