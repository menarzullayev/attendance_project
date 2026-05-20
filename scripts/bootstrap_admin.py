"""Create initial admin user (production bootstrap).

Run: uv run python scripts/bootstrap_admin.py --email admin@sammu.uz
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import secrets
import string
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "apps" / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from loguru import logger  # noqa: E402
from sqlalchemy import select  # noqa: E402

from infrastructure.db import AuthUserModel, session_scope  # noqa: E402
from infrastructure.security import hash_password  # noqa: E402


def _generate_password(length: int = 24) -> str:
    """Strong random password."""
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    return "".join(secrets.choice(alphabet) for _ in range(length))


async def create_admin(email: str, password: str | None) -> None:
    if password is None:
        password = _generate_password()
        logger.bind(email=email).info("generated random password")

    pwd_hash = hash_password(password)

    async with session_scope() as session:
        stmt = select(AuthUserModel).where(AuthUserModel.email == email)
        existing = (await session.execute(stmt)).scalar_one_or_none()

        if existing:
            print(f"⚠ User {email} already exists. Updating password...")
            existing.password_hash = pwd_hash
            existing.role = "super_admin"
            existing.is_active = True
        else:
            print(f"▶ Creating super_admin user {email}")
            session.add(
                AuthUserModel(
                    email=email,
                    password_hash=pwd_hash,
                    role="super_admin",
                    is_active=True,
                )
            )

    print(f"\n✓ Admin ready.")
    print(f"  Email:    {email}")
    print(f"  Password: {password}")
    print("\n⚠️  SAVE THIS PASSWORD NOW — won't be shown again.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True)
    parser.add_argument(
        "--password",
        default=None,
        help="If omitted, prompts interactively or generates random",
    )
    parser.add_argument(
        "--generate",
        action="store_true",
        help="Generate random secure password",
    )
    args = parser.parse_args()

    password = args.password
    if password is None and not args.generate:
        password = getpass.getpass("Password (leave empty to generate): ").strip()
        if not password:
            password = None

    asyncio.run(create_admin(args.email, password))
    return 0


if __name__ == "__main__":
    sys.exit(main())
