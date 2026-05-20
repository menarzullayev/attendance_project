"""Yii2 user mapping tests."""

from __future__ import annotations

from infrastructure.yii2 import Yii2HttpClient


def test_user_mapper_handles_minimal_payload() -> None:
    client = Yii2HttpClient()
    user = client._user_from_dict(
        {
            "id": 123,
            "full_name": "Test User",
            "role": "student",
        }
    )
    assert user.id == 123
    assert user.full_name == "Test User"
    assert user.role.value == "student"
    assert user.is_active is True
    assert user.photo_url is None


def test_user_mapper_full_payload() -> None:
    client = Yii2HttpClient()
    user = client._user_from_dict(
        {
            "id": 42,
            "full_name": "Aliyev Akmal",
            "role": "teacher",
            "group_id": 101,
            "department_id": 5,
            "faculty_id": 1,
            "photo_url": "https://example.com/photo.jpg",
            "email": "akmal@sammu.uz",
            "phone": "+998901234567",
            "is_active": False,
        }
    )
    assert user.id == 42
    assert user.role.value == "teacher"
    assert user.group_id == 101
    assert user.department_id == 5
    assert user.faculty_id == 1
    assert user.photo_url == "https://example.com/photo.jpg"
    assert user.email == "akmal@sammu.uz"
    assert user.phone == "+998901234567"
    assert user.is_active is False
