"""AES-256-GCM encryption for sensitive data (embeddings, snapshots).

Per ADR-007: biometric data MUST be encrypted at rest.
"""

from __future__ import annotations

import base64
import os
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from loguru import logger


class EncryptionError(Exception):
    """Encryption or decryption failure."""


class AES256GCM:
    """AES-256-GCM authenticated encryption."""

    KEY_BYTES = 32  # AES-256
    NONCE_BYTES = 12  # GCM standard

    def __init__(self, key: bytes) -> None:
        if len(key) != self.KEY_BYTES:
            raise EncryptionError(
                f"Key must be {self.KEY_BYTES} bytes, got {len(key)}"
            )
        self._aead = AESGCM(key)

    def encrypt(self, plaintext: bytes, associated_data: bytes | None = None) -> bytes:
        """Returns: nonce || ciphertext || tag (all concatenated)."""
        nonce = os.urandom(self.NONCE_BYTES)
        ct = self._aead.encrypt(nonce, plaintext, associated_data)
        return nonce + ct

    def decrypt(self, blob: bytes, associated_data: bytes | None = None) -> bytes:
        if len(blob) < self.NONCE_BYTES + 16:
            raise EncryptionError("ciphertext too short")
        nonce, ct = blob[: self.NONCE_BYTES], blob[self.NONCE_BYTES :]
        try:
            return self._aead.decrypt(nonce, ct, associated_data)
        except Exception as e:
            raise EncryptionError(f"decryption failed: {e}") from e


@lru_cache(maxsize=1)
def get_cipher() -> AES256GCM:
    """Singleton cipher from env-loaded key."""
    from config.settings import get_settings

    key_b64 = os.getenv("ENCRYPTION_KEY_AES256", "")
    if not key_b64:
        # Dev fallback — derive deterministic key (NOT for prod)
        import hashlib

        settings = get_settings()
        if settings.is_production:
            raise EncryptionError(
                "ENCRYPTION_KEY_AES256 must be set in production"
            )
        logger.warning("ENCRYPTION_KEY_AES256 not set; using dev-only derived key")
        key = hashlib.sha256(b"attendance-dev-only-do-not-use-in-prod").digest()
    else:
        key = base64.b64decode(key_b64)
    return AES256GCM(key)


def generate_key() -> str:
    """Generate a fresh AES-256 key, return base64."""
    return base64.b64encode(os.urandom(32)).decode()
