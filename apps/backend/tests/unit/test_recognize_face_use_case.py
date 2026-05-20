"""Unit tests for RecognizeFaceUseCase (mocked adapters)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence
from uuid import uuid4

import numpy as np
import pytest

from adapters.ai import (
    BoundingBox,
    DetectedFace,
    IFaceDetector,
    IFaceRecognizer,
    IVectorStore,
)
from adapters.repositories import IRecognitionEventRepository, IUserRepository
from adapters.storage import IStorageBackend
from domain.entities import RecognitionEvent, Role, User
from domain.value_objects import Confidence, Embedding, FaceMatch
from use_cases.recognize_face import RecognizeFaceUseCase


# ─── Mock adapters ───


class FakeDetector(IFaceDetector):
    def __init__(self, n_faces: int = 1) -> None:
        self.n_faces = n_faces

    async def detect(self, frame):  # type: ignore[no-untyped-def]
        return [
            DetectedFace(
                bbox=BoundingBox(x=10, y=10, width=50, height=60),
                detection_score=0.99,
            )
            for _ in range(self.n_faces)
        ]


class FakeRecognizer(IFaceRecognizer):
    async def embed(self, frame, face):  # type: ignore[no-untyped-def]
        return Embedding(vector=np.ones(512, dtype=np.float32))


class FakeVectorStore(IVectorStore):
    def __init__(self, match: FaceMatch | None = None) -> None:
        self.match = match

    async def search(self, embedding, *, top_k=1, threshold=0.5):  # type: ignore[no-untyped-def]
        return [self.match] if self.match else []

    async def upsert(self, user_id, embedding):  # type: ignore[no-untyped-def]
        pass

    async def delete(self, user_id):  # type: ignore[no-untyped-def]
        pass


class FakeEventRepo(IRecognitionEventRepository):
    def __init__(self, recent_exists: bool = False) -> None:
        self.events: list[RecognitionEvent] = []
        self.recent_exists = recent_exists

    async def append(self, event):  # type: ignore[no-untyped-def]
        self.events.append(event)
        return event

    async def exists_recent(self, user_id, camera_id, within_seconds):  # type: ignore[no-untyped-def]
        return self.recent_exists

    async def get_by_id(self, event_id):  # type: ignore[no-untyped-def]
        return None

    async def list_today(self, *, limit=100, offset=0):  # type: ignore[no-untyped-def]
        return []

    async def list_pending_sync(self, limit=100):  # type: ignore[no-untyped-def]
        return []

    async def mark_synced(self, event_ids):  # type: ignore[no-untyped-def]
        return 0

    async def mark_failed(self, event_ids, error):  # type: ignore[no-untyped-def]
        return 0

    async def first_seen_today(self, user_id):  # type: ignore[no-untyped-def]
        return None


class FakeUserRepo(IUserRepository):
    def __init__(self, user: User | None = None) -> None:
        self.user = user

    async def get_by_id(self, user_id):  # type: ignore[no-untyped-def]
        return self.user

    async def list(self, **kwargs):  # type: ignore[no-untyped-def]
        return [self.user] if self.user else []

    async def upsert(self, user):  # type: ignore[no-untyped-def]
        return user

    async def delete(self, user_id):  # type: ignore[no-untyped-def]
        pass

    async def count(self):  # type: ignore[no-untyped-def]
        return 1 if self.user else 0


class FakeStorage(IStorageBackend):
    async def save(self, key, data, content_type):  # type: ignore[no-untyped-def]
        return f"/storage/{key}"

    async def get(self, key):  # type: ignore[no-untyped-def]
        return b""

    async def delete(self, key):  # type: ignore[no-untyped-def]
        pass

    async def url(self, key, expires_in=3600):  # type: ignore[no-untyped-def]
        return f"/storage/{key}"

    async def exists(self, key):  # type: ignore[no-untyped-def]
        return True


# ─── Tests ───


@pytest.mark.asyncio
async def test_no_faces_detected_returns_empty() -> None:
    uc = RecognizeFaceUseCase(
        detector=FakeDetector(n_faces=0),
        recognizer=FakeRecognizer(),
        vector_store=FakeVectorStore(match=None),
        event_repo=FakeEventRepo(),
        user_repo=FakeUserRepo(),
        storage=FakeStorage(),
    )
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    result = await uc.execute(frame, camera_id=1)
    assert result == []


@pytest.mark.asyncio
async def test_high_confidence_match_creates_event() -> None:
    user = User(id=42, full_name="Test User", role=Role.STUDENT)
    match = FaceMatch(user_id=42, confidence=Confidence(0.85))
    repo = FakeEventRepo(recent_exists=False)

    uc = RecognizeFaceUseCase(
        detector=FakeDetector(n_faces=1),
        recognizer=FakeRecognizer(),
        vector_store=FakeVectorStore(match=match),
        event_repo=repo,
        user_repo=FakeUserRepo(user=user),
        storage=FakeStorage(),
    )
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    result = await uc.execute(frame, camera_id=1)

    assert len(result) == 1
    assert len(repo.events) == 1
    assert repo.events[0].user_id == 42
    assert repo.events[0].full_name == "Test User"


@pytest.mark.asyncio
async def test_low_confidence_match_skipped() -> None:
    user = User(id=42, full_name="Test User", role=Role.STUDENT)
    match = FaceMatch(user_id=42, confidence=Confidence(0.3))
    repo = FakeEventRepo()

    uc = RecognizeFaceUseCase(
        detector=FakeDetector(n_faces=1),
        recognizer=FakeRecognizer(),
        vector_store=FakeVectorStore(match=match),
        event_repo=repo,
        user_repo=FakeUserRepo(user=user),
        storage=FakeStorage(),
    )
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    result = await uc.execute(frame, camera_id=1)

    assert result == []
    assert len(repo.events) == 0


@pytest.mark.asyncio
async def test_recent_duplicate_skipped() -> None:
    user = User(id=42, full_name="Test User", role=Role.STUDENT)
    match = FaceMatch(user_id=42, confidence=Confidence(0.85))
    repo = FakeEventRepo(recent_exists=True)  # dedupe!

    uc = RecognizeFaceUseCase(
        detector=FakeDetector(n_faces=1),
        recognizer=FakeRecognizer(),
        vector_store=FakeVectorStore(match=match),
        event_repo=repo,
        user_repo=FakeUserRepo(user=user),
        storage=FakeStorage(),
    )
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    result = await uc.execute(frame, camera_id=1)

    assert result == []
    assert len(repo.events) == 0


@pytest.mark.asyncio
async def test_unknown_user_skipped() -> None:
    match = FaceMatch(user_id=999, confidence=Confidence(0.85))
    repo = FakeEventRepo()

    uc = RecognizeFaceUseCase(
        detector=FakeDetector(n_faces=1),
        recognizer=FakeRecognizer(),
        vector_store=FakeVectorStore(match=match),
        event_repo=repo,
        user_repo=FakeUserRepo(user=None),  # not in DB
        storage=FakeStorage(),
    )
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    result = await uc.execute(frame, camera_id=1)

    assert result == []
