"""Unit tests — model path resolution functions."""

from __future__ import annotations

from pathlib import Path


class TestDetectionModelsDir:
    def test_uses_env_var(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("MODELS_DETECTION_DIR", str(tmp_path))
        from pipeline.model_paths import detection_models_dir

        assert detection_models_dir() == tmp_path

    def test_uses_bundled_when_onnx_exists(self, monkeypatch, tmp_path) -> None:
        monkeypatch.delenv("MODELS_DETECTION_DIR", raising=False)
        monkeypatch.setenv("ATTENDANCE_HOME", str(tmp_path))
        bundled = tmp_path / "models" / "detection"
        bundled.mkdir(parents=True)
        (bundled / "model.onnx").write_bytes(b"fake")
        from pipeline.model_paths import detection_models_dir

        assert detection_models_dir() == bundled

    def test_falls_back_to_cache(self, monkeypatch, tmp_path) -> None:
        monkeypatch.delenv("MODELS_DETECTION_DIR", raising=False)
        monkeypatch.setenv("ATTENDANCE_HOME", str(tmp_path))
        # No bundled dir — falls back to ~/.cache/sas_models
        from pipeline.model_paths import detection_models_dir

        result = detection_models_dir()
        assert "sas_models" in str(result)


class TestInsightfaceModelsDir:
    def test_uses_env_var(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("MODELS_INSIGHTFACE_DIR", str(tmp_path))
        from pipeline.model_paths import insightface_models_dir

        assert insightface_models_dir() == tmp_path

    def test_uses_bundled_when_onnx_exists(self, monkeypatch, tmp_path) -> None:
        monkeypatch.delenv("MODELS_INSIGHTFACE_DIR", raising=False)
        monkeypatch.setenv("ATTENDANCE_HOME", str(tmp_path))
        bundled = tmp_path / "models" / "insightface" / "sub"
        bundled.mkdir(parents=True)
        (bundled / "model.onnx").write_bytes(b"fake")
        from pipeline.model_paths import insightface_models_dir

        assert insightface_models_dir() == tmp_path / "models" / "insightface"

    def test_falls_back_to_insightface_models(self, monkeypatch, tmp_path) -> None:
        monkeypatch.delenv("MODELS_INSIGHTFACE_DIR", raising=False)
        monkeypatch.setenv("ATTENDANCE_HOME", str(tmp_path))
        from pipeline.model_paths import insightface_models_dir

        result = insightface_models_dir()
        assert ".insightface" in str(result)
