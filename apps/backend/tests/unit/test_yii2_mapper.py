"""Yii2 batch-profile-photos user mapping tests."""

from __future__ import annotations

from infrastructure.yii2 import Yii2HttpClient


def test_user_mapper_handles_minimal_batch_payload() -> None:
    client = Yii2HttpClient()
    user = client._user_from_batch(
        {
            "user_id": 123,
            "full_name": "Test User",
        }
    )
    assert user.id == 123
    assert user.full_name == "Test User"
    assert user.role.value == "teacher"
    assert user.is_active is True
    assert user.photo_url is None


def test_user_mapper_full_batch_payload() -> None:
    client = Yii2HttpClient()
    user = client._user_from_batch(
        {
            "user_id": 42,
            "full_name": "Aliyev Akmal",
            "photo_url": "https://example.com/photo.jpg",
        }
    )
    assert user.id == 42
    assert user.full_name == "Aliyev Akmal"
    assert user.role.value == "teacher"
    assert user.group_id is None
    assert user.department_id is None
    assert user.faculty_id is None
    assert user.photo_url == "https://example.com/photo.jpg"
    assert user.email is None
    assert user.phone is None
    assert user.is_active is True
