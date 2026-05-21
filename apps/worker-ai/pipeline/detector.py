"""Legacy re-exports.

`BBox` and `FaceDetection` originally lived here. They have moved to
`face_pipeline.py` (alongside the new composite `FacePipeline`). This module
re-exports them so that downstream code (`tracker.py`, tests, etc.) does not
break.

The original `InsightFacePipeline` class was removed in favour of
`FacePipeline`, which composes the dynamic detection/landmark/recognition
registries instead of hardcoding a single InsightFace bundle.
"""

from __future__ import annotations

from .face_pipeline import BBox, FaceDetection

__all__ = ["BBox", "FaceDetection"]
