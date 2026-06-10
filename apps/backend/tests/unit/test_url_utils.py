"""Unit tests — URL credential masking."""

from __future__ import annotations

import pytest

from infrastructure.url_utils import mask_rtsp_url


class TestMaskRtspUrl:
    def test_no_scheme_returns_unchanged(self) -> None:
        assert mask_rtsp_url("admin:pass@192.168.1.1") == "admin:pass@192.168.1.1"

    def test_no_credentials_returns_unchanged(self) -> None:
        url = "rtsp://192.168.1.1/stream"
        assert mask_rtsp_url(url) == url

    def test_password_is_masked(self) -> None:
        result = mask_rtsp_url("rtsp://admin:secret@192.168.1.100:554/main")
        assert "secret" not in result
        assert "admin:***@" in result
        assert "192.168.1.100:554" in result

    def test_password_only_uses_host_only(self) -> None:
        result = mask_rtsp_url("rtsp://:pass@192.168.1.1/live")
        assert "pass" not in result

    def test_preserves_port(self) -> None:
        result = mask_rtsp_url("rtsp://user:pw@cam.local:8554/ch1")
        assert "cam.local:8554" in result
        assert "user:***@" in result

    def test_no_port_preserved(self) -> None:
        result = mask_rtsp_url("rtsp://u:p@10.0.0.1/stream")
        assert "***" in result
        assert "10.0.0.1" in result

    def test_empty_string(self) -> None:
        assert mask_rtsp_url("") == ""
