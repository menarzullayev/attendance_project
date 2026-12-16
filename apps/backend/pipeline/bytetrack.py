"""BYTETrack — multi-object tracker (pure numpy, no external deps).

Based on: "ByteTrack: Multi-Object Tracking by Associating Every Detection Box"
Zhang et al., ECCV 2022  https://arxiv.org/abs/2110.06864

Kalman filter state: [cx, cy, w, h, vcx, vcy, vw, vh]
  (cx, cy) = bbox centre,  w/h = width/height,  v* = velocities

Main benefit over simple IoU tracker:
  During momentary occlusion (face turns away) the Kalman filter predicts
  where the bbox should be, so IoU matching still works when the face
  reappears 1-2 frames later.
"""

from __future__ import annotations

import time as _time
from typing import Any

import numpy as np

# ── Kalman filter ──────────────────────────────────────────────────────────────


class _KF:
    """Shared stateless Kalman filter (constant-velocity model, 4D observations)."""

    # State transition  F: pos += vel each step
    F = np.eye(8)
    for _i in range(4):
        F[_i, _i + 4] = 1.0

    # Observation  H: only observe position (cx,cy,w,h)
    H = np.eye(4, 8)

    @staticmethod
    def _q(h: float) -> np.ndarray:
        """Process noise std — scales with box height."""
        s = max(h * 0.05, 1.0)
        return np.array([s, s, s * 0.5, s, s * 5, s * 5, s * 0.5, s * 5])

    @staticmethod
    def _r(h: float) -> np.ndarray:
        """Measurement noise std."""
        s = max(h * 0.025, 0.5)
        return np.array([s, s, s * 0.25, s])

    @classmethod
    def init(cls, meas: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        mean = np.r_[meas, np.zeros(4)]
        cov = np.diag(cls._q(meas[3]) ** 2)
        return mean, cov

    @classmethod
    def predict(cls, m: np.ndarray, cov: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        q = np.diag(cls._q(m[3]) ** 2)
        return cls.F @ m, cls.F @ cov @ cls.F.T + q

    @classmethod
    def update(cls, m: np.ndarray, cov: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        r = np.diag(cls._r(m[3]) ** 2)
        s = cls.H @ cov @ cls.H.T + r
        k = cov @ cls.H.T @ np.linalg.inv(s)
        m = m + k @ (z - cls.H @ m)
        cov = (np.eye(8) - k @ cls.H) @ cov
        return m, cov


# ── STrack — single track ──────────────────────────────────────────────────────

_tid_counter = 0


def _next_tid() -> int:
    global _tid_counter  # noqa: PLW0603
    _tid_counter += 1
    return _tid_counter


class STrack:
    """One tracked object with Kalman state + recognition fields.

    Recognition fields (user_id, confidence, …) are filled by ai_worker
    after embedding search — they are not part of tracking logic.
    """

    __slots__ = (
        "tid",
        "hits",
        "lost_frames",
        "last_update_ts",
        "mean",
        "cov",
        # recognition (set by ai_worker._process_frame)
        "user_id",
        "sammu_user_id",
        "full_name",
        "role",
        "confidence",
        "recognized",
        "snapshot_url",
        "local_only",
        # best-confidence frame accumulator
        "best_sim",
        "best_frame",
        "best_bbox",
        # accuracy-review metrics, accumulated over the life of the track
        "first_seen_ts",
        "recognized_frames",
        "sim_min",
        "sim_max",
        "sim_sum",
        "best_frontality",
        "best_det_score",
        "best_margin",
        "best_candidates",
        "best_faces_in_frame",
        "best_frame_brightness",
        # identity vote: per matched user, the frames that named them and their best frame
        "votes",
        "first_user_id",
        # new-track gate in shadow mode (RPT-6 14.2): the highest detection score the track ever had
        "det_max",
    )

    def __init__(self, xywh: np.ndarray) -> None:
        self.tid = _next_tid()
        self.hits = 1
        self.lost_frames = 0
        self.last_update_ts = _time.monotonic()
        cx = xywh[0] + xywh[2] / 2
        cy = xywh[1] + xywh[3] / 2
        self.mean, self.cov = _KF.init(np.array([cx, cy, xywh[2], xywh[3]]))

        # recognition
        self.user_id: int | None = None
        self.sammu_user_id: int | None = None
        self.full_name: str | None = None
        self.role: str | None = None
        self.confidence: float = 0.0
        self.recognized: bool = False
        self.snapshot_url: str | None = None
        self.local_only: bool = False
        self.best_sim: float = 0.0
        self.best_frame: np.ndarray | None = None
        self.best_bbox: tuple[int, int, int, int] | None = None

        # review metrics
        self.first_seen_ts: float = self.last_update_ts
        self.recognized_frames: int = 0
        self.sim_min: float | None = None
        self.sim_max: float | None = None
        self.sim_sum: float = 0.0
        self.best_frontality: float = 0.0
        self.best_det_score: float = 0.0
        self.best_margin: float | None = None
        self.best_candidates: list[dict] = []
        self.best_faces_in_frame: int = 0
        self.best_frame_brightness: float = 0.0
        self.votes: dict[int, dict[str, Any]] = {}
        self.first_user_id: int | None = None
        self.det_max: float = 0.0

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        """Current (x, y, w, h) from Kalman predicted position."""
        cx, cy, w, h = self.mean[:4]
        return (int(cx - w / 2), int(cy - h / 2), int(max(w, 1)), int(max(h, 1)))

    def predict(self) -> None:
        self.mean, self.cov = _KF.predict(self.mean, self.cov)

    def update_kalman(self, xywh: np.ndarray) -> None:
        cx = xywh[0] + xywh[2] / 2
        cy = xywh[1] + xywh[3] / 2
        self.mean, self.cov = _KF.update(self.mean, self.cov, np.array([cx, cy, xywh[2], xywh[3]]))
        self.hits += 1
        self.lost_frames = 0
        self.last_update_ts = _time.monotonic()


# ── IoU matching ───────────────────────────────────────────────────────────────


def _iou_matrix(dets: np.ndarray, trks: np.ndarray) -> np.ndarray:
    """(N,4) × (M,4) xywh → (N,M) IoU matrix."""
    if dets.shape[0] == 0 or trks.shape[0] == 0:
        return np.zeros((len(dets), len(trks)), dtype=np.float32)

    d = dets.copy()
    d[:, 2] += d[:, 0]
    d[:, 3] += d[:, 1]
    t = trks.copy()
    t[:, 2] += t[:, 0]
    t[:, 3] += t[:, 1]

    iou = np.zeros((len(d), len(t)), dtype=np.float32)
    for i, di in enumerate(d):
        iw = np.maximum(0.0, np.minimum(di[2], t[:, 2]) - np.maximum(di[0], t[:, 0]))
        ih = np.maximum(0.0, np.minimum(di[3], t[:, 3]) - np.maximum(di[1], t[:, 1]))
        inter = iw * ih
        area_d = (di[2] - di[0]) * (di[3] - di[1])
        area_t = (t[:, 2] - t[:, 0]) * (t[:, 3] - t[:, 1])
        iou[i] = inter / np.maximum(area_d + area_t - inter, 1e-7)
    return iou


def _greedy_assign(
    iou: np.ndarray, thresh: float
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Greedy assignment — sort pairs by IoU desc, assign greedily."""
    n_det, n_trk = iou.shape
    matched_d: set[int] = set()
    matched_t: set[int] = set()
    matches: list[tuple[int, int]] = []

    pairs = sorted(
        ((iou[r, c], r, c) for r in range(n_det) for c in range(n_trk) if iou[r, c] >= thresh),
        reverse=True,
    )
    for _, r, c in pairs:
        if r not in matched_d and c not in matched_t:
            matches.append((r, c))
            matched_d.add(r)
            matched_t.add(c)

    return (
        matches,
        [r for r in range(n_det) if r not in matched_d],
        [c for c in range(n_trk) if c not in matched_t],
    )


# ── BYTETracker ────────────────────────────────────────────────────────────────


class BYTETracker:
    """Two-round BYTETrack tracker.

    Args:
        max_lost         : grace frames before a track is declared lost (expired)
        min_hits         : frames a new track must be seen before it counts
        iou_thresh       : IoU threshold for round-1 matching
        max_lost_seconds : wall-clock grace period; expires a track once it has
            gone unmatched this long regardless of how many frames were
            processed. A frame count alone only means a fixed duration if the
            pipeline really runs at the assumed FPS, which it does not — the AI
            thread processes whatever it can keep up with.
    """

    def __init__(
        self,
        max_lost: int = 30,
        min_hits: int = 3,
        iou_thresh: float = 0.3,
        max_lost_seconds: float | None = None,
    ) -> None:
        self.max_lost = max_lost
        self.min_hits = min_hits
        self.iou_thresh = iou_thresh
        self.max_lost_seconds = max_lost_seconds
        self._confirmed: list[STrack] = []  # hits >= min_hits
        self._tentative: list[STrack] = []  # new, not yet confirmed

    def flush(self) -> list[STrack]:
        """Drop all state and return the confirmed tracks that were still open.

        Used when a tracker is retired while people may still be mid-track, so
        their visits are emitted instead of silently discarded.
        """
        pending = self._confirmed
        self._confirmed = []
        self._tentative = []
        return pending

    # ── public API ────────────────────────────────────────────────────────────

    def update(
        self, detections: list[tuple[int, int, int, int]]
    ) -> tuple[list[STrack], list[STrack]]:
        """One frame update.

        detections : list of (x, y, w, h)

        Returns:
            active_per_det : one STrack per detection (same order)
            lost_tracks    : tracks that just exceeded max_lost
        """
        dets = np.array(detections, dtype=np.float32).reshape(-1, 4)
        return self._step(dets)

    # ── internal ──────────────────────────────────────────────────────────────

    def _round1(
        self, dets: np.ndarray, det_to_track: dict[int, STrack]
    ) -> tuple[list[int], list[int]]:
        """Match dets → confirmed tracks. Returns (unmatched_dets, unmatched_conf)."""
        if len(dets) == 0:
            # No detections — all confirmed tracks are unmatched
            return [], list(range(len(self._confirmed)))
        if not self._confirmed:
            return list(range(len(dets))), []
        trk_arr = np.array([t.bbox for t in self._confirmed], dtype=np.float32)
        matches, unmatched_dets, unmatched_conf = _greedy_assign(
            _iou_matrix(dets, trk_arr), self.iou_thresh
        )
        for di, ti in matches:
            self._confirmed[ti].update_kalman(dets[di])
            det_to_track[di] = self._confirmed[ti]
        return unmatched_dets, unmatched_conf

    def _round2(
        self,
        dets: np.ndarray,
        unmatched_dets: list[int],
        det_to_track: dict[int, STrack],
    ) -> list[int]:
        """Match remaining dets → tentative tracks. Returns still-unmatched det indices.

        Matching only. Ageing and promotion of tentative tracks used to live
        here, but this method returns early whenever a frame leaves no
        detection unmatched — so on those frames tentative tracks neither aged
        nor got promoted. Stale tentative tracks then piled up forever and
        could later capture a different person's box through IoU. Both now run
        unconditionally in _step().
        """
        if not unmatched_dets or not self._tentative:
            return unmatched_dets
        rem = dets[unmatched_dets]
        trk_arr = np.array([t.bbox for t in self._tentative], dtype=np.float32)
        matches, still_unmatched, _unmatched_tent_idx = _greedy_assign(
            _iou_matrix(rem, trk_arr), 0.5
        )
        for di2, ti2 in matches:
            orig_di = unmatched_dets[di2]
            self._tentative[ti2].update_kalman(dets[orig_di])
            det_to_track[orig_di] = self._tentative[ti2]
        return [unmatched_dets[i] for i in still_unmatched]

    def _is_lost(self, track: STrack, now: float) -> bool:
        if track.lost_frames > self.max_lost:
            return True
        if self.max_lost_seconds is not None:
            return (now - track.last_update_ts) > self.max_lost_seconds
        return False

    def _step(self, dets: np.ndarray) -> tuple[list[STrack], list[STrack]]:
        n = len(dets)
        now = _time.monotonic()

        for t in self._confirmed + self._tentative:
            t.predict()

        det_to_track: dict[int, STrack] = {}
        unmatched_dets, unmatched_conf = self._round1(dets, det_to_track)
        unmatched_dets = self._round2(dets, unmatched_dets, det_to_track)

        # New tentative tracks for still-unmatched detections
        for di in unmatched_dets:
            t = STrack(dets[di])
            self._tentative.append(t)
            det_to_track[di] = t

        # Age every track that received no detection this frame. Confirmed
        # tracks are addressed by index into the pre-promotion list, so this
        # has to happen before promotion below.
        matched_ids = {id(t) for t in det_to_track.values()}
        for ti in unmatched_conf:
            self._confirmed[ti].lost_frames += 1
        for t in self._tentative:
            if id(t) not in matched_ids:
                t.lost_frames += 1

        # Promote tentative tracks that have now been seen enough times.
        still_tentative: list[STrack] = []
        for t in self._tentative:
            if t.hits >= self.min_hits:
                self._confirmed.append(t)
            else:
                still_tentative.append(t)
        self._tentative = still_tentative

        # Expire tracks past the frame budget or the wall-clock grace period.
        expired = [t for t in self._confirmed if self._is_lost(t, now)]
        self._confirmed = [t for t in self._confirmed if not self._is_lost(t, now)]
        self._tentative = [t for t in self._tentative if not self._is_lost(t, now)]

        # Per-detection result (pad with new STrack if mapping incomplete)
        active = [det_to_track.get(di) or STrack(dets[di]) for di in range(n)]
        return active, expired
