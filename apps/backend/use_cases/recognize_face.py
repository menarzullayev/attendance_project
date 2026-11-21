"""RecognizeFace use case — core attendance recording logic."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from loguru import logger

from adapters.ai import IFaceDetector, IFaceRecognizer, IVectorStore
from adapters.repositories import IRecognitionEventRepository, IUserRepository
from adapters.storage import IStorageBackend
from domain.entities import RecognitionEvent
from domain.exceptions import (
    DuplicateEventError,
    FaceNotMatchedError,
    LowConfidenceError,
)
from domain.value_objects import Confidence


@dataclass
class RecognizeFaceUseCase:
    """Process a video frame: detect → embed → match → log event."""

    detector: IFaceDetector
    recognizer: IFaceRecognizer
    vector_store: IVectorStore
    event_repo: IRecognitionEventRepository
    user_repo: IUserRepository
    storage: IStorageBackend
    confidence_threshold: float = 0.50
    dedupe_window_seconds: int = 10

    async def execute(
        self,
        frame: npt.NDArray[np.uint8],
        camera_id: int,
    ) -> list[RecognitionEvent]:
        """Process frame; returns list of new recognition events."""
        faces = await self.detector.detect(frame)
        if not faces:
            return []

        logger.bind(camera_id=camera_id, face_count=len(faces)).debug(
            "faces detected"
        )

        events: list[RecognitionEvent] = []
        for face in faces:
            try:
                event = await self._process_single_face(frame, face, camera_id)
                if event is not None:
                    events.append(event)
            except (LowConfidenceError, FaceNotMatchedError, DuplicateEventError) as e:
                logger.bind(camera_id=camera_id).debug(f"skipped: {e}")
                continue

        return events

    async def _process_single_face(
        self,
        frame: npt.NDArray[np.uint8],
        face: object,
        camera_id: int,
    ) -> RecognitionEvent | None:
        """Process one detected face."""
        embedding = await self.recognizer.embed(frame, face)  # type: ignore[arg-type]

        matches = await self.vector_store.search(
            embedding, top_k=1, threshold=self.confidence_threshold
        )
        if not matches:
            raise FaceNotMatchedError("no match above threshold")

        match = matches[0]
        if match.confidence.is_low():
            raise LowConfidenceError(match.confidence.value)

        # Dedupe: same user, same camera, within window
        if await self.event_repo.exists_recent(
            match.user_id, camera_id, self.dedupe_window_seconds
        ):
            raise DuplicateEventError(
                f"user {match.user_id} on camera {camera_id} within "
                f"{self.dedupe_window_seconds}s"
            )

        user = await self.user_repo.get_by_id(match.user_id)
        if user is None:
            raise FaceNotMatchedError(f"matched user {match.user_id} not in DB")

        # Save snapshot
        snapshot_url = await self._save_snapshot(frame, user.id, camera_id)

        # Append event
        event = RecognitionEvent(
            user_id=user.id,
            full_name=user.full_name,
            role=user.role,
            confidence=match.confidence,
            camera_id=camera_id,
            snapshot_url=snapshot_url,
        )
        saved = await self.event_repo.append(event)

        logger.bind(
            user_id=user.id,
            confidence=float(match.confidence.value),
            event_id=str(saved.id),
        ).info("face recognized")

        return saved

    async def _save_snapshot(
        self, frame: npt.NDArray[np.uint8], user_id: int, camera_id: int
    ) -> str:
        """Persist snapshot and return URL."""
        import cv2
        from datetime import datetime

        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            return ""
        key = (
            f"snapshots/{datetime.utcnow():%Y-%m-%d}/cam-{camera_id}/"
            f"user-{user_id}-{datetime.utcnow():%H%M%S}.jpg"
        )
        return await self.storage.save(key, buf.tobytes(), "image/jpeg")
