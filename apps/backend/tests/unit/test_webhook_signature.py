"""Test HMAC signature verification for Yii2 webhooks."""

from __future__ import annotations

import hashlib
import hmac
import os

import pytest

from presentation.api.v1.webhooks import _verify_signature


@pytest.fixture(autouse=True)
def _set_secret(monkeypatch):  # type: ignore[no-untyped-def]
    """Reset YII2_WEBHOOK_SECRET to a known value for tests."""
    # Force settings reload
    from config.settings import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("YII2_WEBHOOK_SECRET", "test-secret-123")


class TestWebhookSignature:
    def test_valid_signature_accepted(self) -> None:
        body = b'{"event":"user.created","data":{}}'
        secret = "test-secret-123"
        expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        assert _verify_signature(body, expected)

    def test_invalid_signature_rejected(self) -> None:
        body = b'{"event":"user.created","data":{}}'
        assert not _verify_signature(body, "wrong-signature")

    def test_missing_signature_rejected(self) -> None:
        body = b'{"event":"user.created"}'
        assert not _verify_signature(body, None)
        assert not _verify_signature(body, "")

    def test_tampered_body_rejected(self) -> None:
        body1 = b'{"event":"user.created","data":{"id":1}}'
        body2 = b'{"event":"user.created","data":{"id":999}}'
        secret = "test-secret-123"
        sig1 = hmac.new(secret.encode(), body1, hashlib.sha256).hexdigest()
        # Same signature, different body → reject
        assert not _verify_signature(body2, sig1)
