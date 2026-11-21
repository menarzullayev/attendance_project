"""Generate AES-256 encryption key for embeddings.

Run: uv run python scripts/generate_encryption_key.py
"""

from __future__ import annotations

import sys


def main() -> int:
    """Print a fresh AES-256 key (base64)."""
    sys.path.insert(0, "apps/backend")
    from infrastructure.security.encryption import generate_key

    key = generate_key()
    print(f"\n▶ Fresh AES-256 key:\n  ENCRYPTION_KEY_AES256={key}\n")
    print("Save to: config/secrets/<env>.secrets.env")
    print("⚠️  This key encrypts biometric embeddings. KEEP IT SAFE.")
    print("⚠️  Rotating this key requires re-encrypting ALL embeddings.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
