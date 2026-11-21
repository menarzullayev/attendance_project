"""Password hashing unit tests."""

from __future__ import annotations

from infrastructure.security import hash_password, verify_password


class TestPasswordHashing:
    def test_hash_is_different_from_plaintext(self) -> None:
        h = hash_password("password123")
        assert h != "password123"
        assert h.startswith("$2b$")

    def test_verify_correct_password(self) -> None:
        h = hash_password("Test1234!")
        assert verify_password("Test1234!", h)

    def test_verify_wrong_password(self) -> None:
        h = hash_password("Test1234!")
        assert not verify_password("wrong", h)

    def test_each_hash_is_unique(self) -> None:
        """Bcrypt uses salt → same password produces different hashes."""
        h1 = hash_password("same")
        h2 = hash_password("same")
        assert h1 != h2
        # But both verify
        assert verify_password("same", h1)
        assert verify_password("same", h2)

    def test_unicode_password(self) -> None:
        h = hash_password("Тест123!@#")
        assert verify_password("Тест123!@#", h)
