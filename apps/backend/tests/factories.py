"""Test data factories using factory_boy."""

from __future__ import annotations

import random
import string
from datetime import datetime
from uuid import uuid4

import factory

from infrastructure.db import (
    AuthUserModel,
    CameraModel,
    DepartmentModel,
    FacultyModel,
    GroupModel,
    RecognitionEventModel,
    UserModel,
)


def _random_email() -> str:
    name = "".join(random.choices(string.ascii_lowercase, k=8))
    return f"{name}@test.sammu.uz"


class FacultyFactory(factory.Factory):
    class Meta:
        model = FacultyModel

    id = factory.Sequence(lambda n: 1000 + n)
    name_uz = factory.Faker("text", max_nb_chars=40)
    name_ru = factory.Faker("text", max_nb_chars=40)
    name_en = "Faculty"
    code = factory.LazyFunction(
        lambda: "".join(random.choices(string.ascii_uppercase, k=4))
    )
    synced_at = factory.LazyFunction(datetime.utcnow)


class DepartmentFactory(factory.Factory):
    class Meta:
        model = DepartmentModel

    id = factory.Sequence(lambda n: 2000 + n)
    faculty_id = 1000
    name_uz = factory.Faker("text", max_nb_chars=40)
    code = factory.LazyFunction(
        lambda: "".join(random.choices(string.ascii_uppercase, k=4))
    )
    synced_at = factory.LazyFunction(datetime.utcnow)


class GroupFactory(factory.Factory):
    class Meta:
        model = GroupModel

    id = factory.Sequence(lambda n: 3000 + n)
    department_id = 2000
    name = factory.LazyFunction(
        lambda: f"{random.choice(['PI', 'KI', 'AI'])}-{random.randint(1, 4)}-{random.randint(20, 25)}"
    )
    year = factory.LazyFunction(lambda: random.randint(1, 4))
    academic_year = "2024-2025"
    synced_at = factory.LazyFunction(datetime.utcnow)


class UserFactory(factory.Factory):
    class Meta:
        model = UserModel

    id = factory.Sequence(lambda n: 10000 + n)
    full_name = factory.Faker("name")
    role = factory.LazyFunction(
        lambda: random.choices(["student", "teacher"], weights=[80, 20])[0]
    )
    group_id = None
    department_id = 2000
    faculty_id = 1000
    photo_url = factory.LazyAttribute(lambda u: f"https://i.pravatar.cc/256?u={u.id}")
    email = factory.LazyFunction(_random_email)
    phone = factory.LazyFunction(
        lambda: f"+9989{random.randint(10000000, 99999999)}"
    )
    is_active = True
    synced_at = factory.LazyFunction(datetime.utcnow)


class CameraFactory(factory.Factory):
    class Meta:
        model = CameraModel

    name = factory.Faker("text", max_nb_chars=20)
    location = factory.Faker("address")
    rtsp_url = factory.LazyFunction(
        lambda: f"rtsp://192.168.1.{random.randint(50, 100)}:554/stream"
    )
    status = "active"


class RecognitionEventFactory(factory.Factory):
    class Meta:
        model = RecognitionEventModel

    id = factory.LazyFunction(uuid4)
    user_id = 10000
    full_name = factory.Faker("name")
    role = "student"
    seen_at = factory.LazyFunction(datetime.utcnow)
    camera_id = 1
    confidence = factory.LazyFunction(lambda: round(random.uniform(0.5, 0.99), 3))
    snapshot_url = None
    status = "pending"


class AuthUserFactory(factory.Factory):
    class Meta:
        model = AuthUserModel

    email = factory.LazyFunction(_random_email)
    password_hash = "$2b$12$abcdefghijklmnopqrstuv1234567890abcdefghijklmnopq"
    role = "admin"
    is_active = True
