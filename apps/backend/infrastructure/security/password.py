"""Password hashing — direct bcrypt (passlib 1.7.4 incompatible with bcrypt>=4)."""

import bcrypt as _bcrypt


def hash_password(password: str) -> str:
    pw = password.encode("utf-8")
    return _bcrypt.hashpw(pw, _bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return _bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
