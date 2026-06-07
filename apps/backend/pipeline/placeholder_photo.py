"""Detect sammu.uz default profile avatars (blue silhouette placeholders).

sammu.uz returns a valid photo_url for users who never uploaded a photo.
The file is a 400×400 generic avatar — not a real face — so embedding
must be skipped and reported separately from face_not_detected.
"""

from __future__ import annotations

import cv2
import numpy as np
import numpy.typing as npt

# Observed on all 83 placeholder downloads (2026-06-06 audit).
_SAMMU_PLACEHOLDER_BYTE_SIZE = 88_793
_PLACEHOLDER_SIZE = (400, 400)


def is_sammu_placeholder_photo(
    image: npt.NDArray[np.uint8],
    *,
    raw_bytes: bytes | None = None,
) -> bool:
    """Return True when image matches sammu.uz default avatar fingerprint."""
    if image is None or image.size == 0:
        return False

    if raw_bytes is not None and len(raw_bytes) == _SAMMU_PLACEHOLDER_BYTE_SIZE:
        return True

    h, w = image.shape[:2]
    if (w, h) != _PLACEHOLDER_SIZE:
        return False

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    white_ratio = float((gray > 240).mean())
    blue_mask = (image[:, :, 0] > 80) & (image[:, :, 1] < 120) & (image[:, :, 2] < 120)
    blue_ratio = float(blue_mask.mean())
    unique_colors = len(np.unique(image.reshape(-1, 3), axis=0))

    return (
        blue_ratio > 0.35
        and white_ratio > 0.5
        and unique_colors < 2_000
    )
