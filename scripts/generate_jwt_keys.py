"""Generate RS256 JWT keys for production.

Run: uv run python scripts/generate_jwt_keys.py [--output /etc/attendance/keys]
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def generate_rsa_keypair(output_dir: Path) -> tuple[Path, Path]:
    """Generate 4096-bit RSA keypair for JWT RS256."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    output_dir.mkdir(parents=True, exist_ok=True)
    private_path = output_dir / "jwt-private.pem"
    public_path = output_dir / "jwt-public.pem"

    if private_path.exists() or public_path.exists():
        print(f"❌ Keys already exist in {output_dir} — refusing to overwrite")
        sys.exit(1)

    print(f"▶ Generating RSA-4096 keypair → {output_dir}")
    key = rsa.generate_private_key(public_exponent=65537, key_size=4096)

    # Private key
    private_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    private_path.write_bytes(private_pem)
    os.chmod(private_path, 0o600)
    print(f"✓ Private key: {private_path} (chmod 600)")

    # Public key
    public_pem = key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    public_path.write_bytes(public_pem)
    os.chmod(public_path, 0o644)
    print(f"✓ Public key:  {public_path} (chmod 644)")

    return private_path, public_path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/etc/attendance/keys"),
        help="Output directory (default: /etc/attendance/keys)",
    )
    args = parser.parse_args()

    private_path, public_path = generate_rsa_keypair(args.output)

    print("\n▶ Add to your secrets file:")
    print(f"  JWT_PRIVATE_KEY_PATH={private_path}")
    print(f"  JWT_PUBLIC_KEY_PATH={public_path}")
    print("\n✅ Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
