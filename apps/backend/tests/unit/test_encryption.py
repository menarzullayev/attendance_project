"""AES-256-GCM encryption unit tests."""

from __future__ import annotations

import os

import pytest

from infrastructure.security.encryption import (
    AES256GCM,
    EncryptionError,
    generate_key,
)


@pytest.fixture
def key() -> bytes:
    return os.urandom(32)


class TestAES256GCM:
    def test_encrypt_decrypt_roundtrip(self, key: bytes) -> None:
        cipher = AES256GCM(key)
        plaintext = b"sensitive embedding data"
        blob = cipher.encrypt(plaintext)
        assert blob != plaintext
        recovered = cipher.decrypt(blob)
        assert recovered == plaintext

    def test_each_encryption_uses_unique_nonce(self, key: bytes) -> None:
        cipher = AES256GCM(key)
        plaintext = b"same data"
        b1 = cipher.encrypt(plaintext)
        b2 = cipher.encrypt(plaintext)
        assert b1 != b2  # nonces differ
        # But both decrypt
        assert cipher.decrypt(b1) == plaintext
        assert cipher.decrypt(b2) == plaintext

    def test_wrong_key_rejects(self, key: bytes) -> None:
        cipher = AES256GCM(key)
        blob = cipher.encrypt(b"secret")

        other_cipher = AES256GCM(os.urandom(32))
        with pytest.raises(EncryptionError):
            other_cipher.decrypt(blob)

    def test_tampered_ciphertext_rejected(self, key: bytes) -> None:
        cipher = AES256GCM(key)
        blob = cipher.encrypt(b"important")
        tampered = blob[:-1] + bytes([blob[-1] ^ 0x01])
        with pytest.raises(EncryptionError):
            cipher.decrypt(tampered)

    def test_invalid_key_size(self) -> None:
        with pytest.raises(EncryptionError, match="32 bytes"):
            AES256GCM(b"too short")

    def test_with_associated_data(self, key: bytes) -> None:
        cipher = AES256GCM(key)
        aad = b"context-id-42"
        blob = cipher.encrypt(b"data", associated_data=aad)
        # Right AAD → ok
        assert cipher.decrypt(blob, associated_data=aad) == b"data"
        # Wrong AAD → error
        with pytest.raises(EncryptionError):
            cipher.decrypt(blob, associated_data=b"wrong-context")

    def test_too_short_blob(self, key: bytes) -> None:
        cipher = AES256GCM(key)
        with pytest.raises(EncryptionError):
            cipher.decrypt(b"x" * 5)


def test_generate_key_returns_32_bytes_base64() -> None:
    import base64

    k = generate_key()
    assert isinstance(k, str)
    decoded = base64.b64decode(k)
    assert len(decoded) == 32
