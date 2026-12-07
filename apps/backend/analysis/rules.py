"""Pure analysis logic: gallery matching, clustering, suspicious-case rules, accuracy report.

No I/O here, so every rule is unit-tested on synthetic vectors. Embeddings are
L2-normalised 512-D float32, so a dot product is the cosine similarity.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

type Vec = npt.NDArray[np.float32]

KINDS = ("low_margin", "likely_wrong_person", "duplicate", "broken_track", "unknown_face", "missed")


@dataclass(frozen=True)
class Thresholds:
    # production gates (copied from the worker settings at run time)
    min_face_px: int = 48
    min_frontality: float = 0.20
    match_sim: float = 0.45
    match_margin: float = 0.05
    # review rules
    # thin evidence = margin < low_margin AND similarity < low_sim. Calibrated 2026-12-08 on the
    # 1 066 human verdicts: flags 42 (4 %) and catches 8 of the 9 wrong-person verdicts.
    low_margin: float = 0.13
    low_sim: float = 0.52
    wrong_person_gap: float = 0.03  # offline best match beats the recorded user by this much
    # same person recorded again on the same camera; 2026-12-08: 967 of the repeats in the last
    # 30 days fell 60-120 s after the first visit, just past AI_DEDUPE_WINDOW_SECONDS=60
    duplicate_window_s: float = 300.0
    broken_track_window_s: float = 120.0
    same_person_sim: float = 0.60  # two faces are the same person (clustering too)
    missed_window_s: float = 120.0  # no event for the matched user this close in time
    missed_sim: float = 0.55  # stricter than match_sim: a missed person must be a clear match
    missed_margin: float = 0.08
    # unknown person = a face matching nobody, seen in >= 3 frames (one cluster) with good quality.
    # 2026-12-08, 30 days: 4 464 of 5 250 unmatched faces were one-off passers-by; this keeps ~227.
    unknown_min_sightings: int = 3
    unknown_min_px: int = 56
    unknown_min_det: float = 0.6
    unknown_min_front: float = 0.25


def normalise(m: npt.NDArray[Any]) -> Vec:
    m = np.asarray(m, dtype=np.float32)
    n = np.linalg.norm(m, axis=-1, keepdims=True)
    return (m / np.maximum(n, 1e-8)).astype(np.float32)


def match_gallery(
    embs: Vec, gallery: Vec, uids: list[int]
) -> list[tuple[int | None, float, int | None, float]]:
    """(top1_uid, top1_sim, top2_uid, top2_sim) per embedding; one gallery vector per user."""
    if len(embs) == 0:
        return []
    if len(gallery) == 0:
        return [(None, 0.0, None, 0.0)] * len(embs)
    sims = embs @ gallery.T
    out = []
    for row in sims:
        order = np.argsort(-row)[:2]
        t1 = (uids[order[0]], float(row[order[0]]))
        t2 = (uids[order[1]], float(row[order[1]])) if len(order) > 1 else (None, 0.0)
        out.append((t1[0], t1[1], t2[0], t2[1]))
    return out


def iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def pick_event_face(
    boxes: list[tuple[int, int, int, int]], event_box: tuple[int, int, int, int] | None
) -> int | None:
    """Index of the detected face the event was recorded for (best IoU >= 0.3)."""
    if event_box is None or not boxes:
        return None
    scores = [iou(b, event_box) for b in boxes]
    best = int(np.argmax(scores))
    return best if scores[best] >= 0.3 else None


def cluster(embs: Vec, threshold: float, block: int = 2048) -> npt.NDArray[np.int64]:
    """Connected components of the 'cosine >= threshold' graph (union-find, blockwise)."""
    n = len(embs)
    parent = np.arange(n)

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = int(parent[i])
        return i

    for s in range(0, n, block):
        sims = embs[s : s + block] @ embs.T
        rows, cols = np.nonzero(sims >= threshold)
        for r, c in zip(rows + s, cols, strict=True):
            if c <= r:
                continue
            a, b = find(int(r)), find(int(c))
            if a != b:
                parent[max(a, b)] = min(a, b)
    return np.array([find(i) for i in range(n)], dtype=np.int64)


def passes_gates(f: dict[str, Any], t: Thresholds) -> bool:
    return (f.get("face_px") or 0) >= t.min_face_px and (
        f.get("frontality") or 0.0
    ) >= t.min_frontality


def find_suspicious(
    events: list[dict[str, Any]],
    faces: list[dict[str, Any]],
    face_cluster: dict[int, int],
    t: Thresholds,
) -> list[dict[str, Any]]:
    """Rule-based review queue.

    events: event_id, day, ts (epoch s), camera_id, user_id, similarity, margin.
    faces: id, event_id, is_event_face, face_px, frontality, top1_uid, top1_sim,
    top2_uid, top2_sim, event_user_sim, emb (normalised).
    """
    event_face = {f["event_id"]: f for f in faces if f["is_event_face"]}
    return [
        *_thin_evidence(events, t),
        *_wrong_person(events, event_face, t),
        *_timeline(events, event_face, t),
        *_unrecorded_faces(events, faces, face_cluster, t),
    ]


def _thin_evidence(events: list[dict[str, Any]], t: Thresholds) -> list[dict[str, Any]]:
    """Recorded with both a close runner-up and a similarity barely over the threshold."""
    out = []
    for e in events:
        sim, margin = e.get("similarity"), e.get("margin")
        if sim is None or margin is None or margin >= t.low_margin or sim >= t.low_sim:
            continue
        score = (margin / t.low_margin + sim / t.low_sim) / 2
        out.append(
            _case(
                "low_margin",
                e,
                None,
                1.0 - score,
                similarity=round(sim, 4),
                margin=round(margin, 4),
            )
        )
    return out


def _wrong_person(
    events: list[dict[str, Any]], event_face: dict[str, dict[str, Any]], t: Thresholds
) -> list[dict[str, Any]]:
    """The offline re-run of the recorded face points at somebody else."""
    out = []
    for e in events:
        f = event_face.get(e["event_id"])
        if (
            f is None
            or f["top1_uid"] is None
            or f["top1_uid"] == e["user_id"]
            or f.get("event_user_sim") is None
        ):
            continue
        own = f["event_user_sim"]
        gap = f["top1_sim"] - own
        if gap >= t.wrong_person_gap:
            out.append(
                _case(
                    "likely_wrong_person",
                    e,
                    f["id"],
                    gap,
                    offline_uid=f["top1_uid"],
                    offline_sim=round(f["top1_sim"], 4),
                    recorded_sim=round(own, 4),
                )
            )
    return out


def _timeline(
    events: list[dict[str, Any]], event_face: dict[str, dict[str, Any]], t: Thresholds
) -> list[dict[str, Any]]:
    """Same person recorded again on the same camera soon after (duplicate);
    one face recorded under two identities close in time (broken track)."""
    out = []
    by_cam: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for e in events:
        by_cam[e["camera_id"]].append(e)
    for cam_events in by_cam.values():
        cam_events.sort(key=lambda e: e["ts"])
        last_by_user: dict[int, dict[str, Any]] = {}
        for i, e in enumerate(cam_events):
            prev = last_by_user.get(e["user_id"])
            if prev is not None and e["ts"] - prev["ts"] <= t.duplicate_window_s:
                gap = e["ts"] - prev["ts"]
                out.append(
                    _case(
                        "duplicate",
                        e,
                        None,
                        1.0 - gap / t.duplicate_window_s,
                        previous_event=prev["event_id"],
                        gap_s=round(gap),
                    )
                )
            last_by_user[e["user_id"]] = e
            out.extend(_split_identity(e, cam_events[:i], event_face, t))
    return out


def _split_identity(
    e: dict[str, Any],
    earlier: list[dict[str, Any]],
    event_face: dict[str, dict[str, Any]],
    t: Thresholds,
) -> list[dict[str, Any]]:
    fa = event_face.get(e["event_id"])
    if fa is None:
        return []
    out = []
    for p in reversed(earlier):
        if e["ts"] - p["ts"] > t.broken_track_window_s:
            break
        fb = event_face.get(p["event_id"])
        if fb is None or p["user_id"] == e["user_id"]:
            continue
        s = float(fa["emb"] @ fb["emb"])
        if s >= t.same_person_sim:
            out.append(
                _case(
                    "broken_track",
                    e,
                    fa["id"],
                    s,
                    other_event=p["event_id"],
                    other_uid=p["user_id"],
                    face_sim=round(s, 4),
                    gap_s=round(e["ts"] - p["ts"]),
                )
            )
    return out


def _unrecorded_faces(
    events: list[dict[str, Any]],
    faces: list[dict[str, Any]],
    face_cluster: dict[int, int],
    t: Thresholds,
) -> list[dict[str, Any]]:
    """Faces no event accounts for: people the system missed, or unknown people."""
    ev = {e["event_id"]: e for e in events}
    recorded: dict[tuple[int, int], list[float]] = defaultdict(list)
    for e in events:
        recorded[(e["camera_id"], e["user_id"])].append(e["ts"])
    out = []
    seen_missed: set[tuple[int, int, int]] = set()
    seen_unknown: set[int] = set()
    sightings = Counter(face_cluster.values())
    for f in faces:
        fe = ev.get(f["event_id"])
        if f["is_event_face"] or fe is None or not passes_gates(f, t):
            continue
        e = fe
        uid, sim = f["top1_uid"], f["top1_sim"] or 0.0
        margin = sim - (f["top2_sim"] or 0.0)
        if uid is not None and sim >= t.missed_sim and margin >= t.missed_margin:
            near = any(
                abs(ts - e["ts"]) <= t.missed_window_s for ts in recorded[(e["camera_id"], uid)]
            )
            bucket = (e["camera_id"], uid, int(e["ts"] // t.missed_window_s))
            if not near and bucket not in seen_missed:
                seen_missed.add(bucket)
                out.append(
                    _case(
                        "missed",
                        e,
                        f["id"],
                        sim,
                        matched_uid=uid,
                        matched_sim=round(sim, 4),
                        margin=round(margin, 4),
                    )
                )
        elif sim < t.match_sim and _clear_face(f, t):
            cid = face_cluster.get(f["id"])
            seen_n = sightings[cid] if cid is not None else 1
            if cid is not None and seen_n >= t.unknown_min_sightings and cid not in seen_unknown:
                seen_unknown.add(cid)  # one case per unknown person (cluster), not per frame
                out.append(
                    _case(
                        "unknown_face",
                        e,
                        f["id"],
                        min(1.0, seen_n / 20),
                        best_sim=round(sim, 4),
                        cluster_id=cid,
                        sightings=seen_n,
                    )
                )
    return out


def _clear_face(f: dict[str, Any], t: Thresholds) -> bool:
    return (
        (f.get("face_px") or 0) >= t.unknown_min_px
        and f.get("det_score", 1.0) >= t.unknown_min_det
        and (f.get("frontality") or 0.0) >= t.unknown_min_front
    )


def _case(
    kind: str, e: dict[str, Any], face_id: int | None, score: float, **detail: Any
) -> dict[str, Any]:
    return {
        "kind": kind,
        "day": e["day"],
        "event_id": e["event_id"],
        "face_id": face_id,
        "score": round(float(score), 4),
        "detail": {"user_id": e["user_id"], **detail},
    }


def summarise_clusters(
    faces: list[dict[str, Any]], labels: npt.NDArray[np.int64], user_of_event: dict[str, int]
) -> list[dict[str, Any]]:
    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for f, c in zip(faces, labels, strict=True):
        groups[int(c)].append(f)
    out = []
    for cid, members in groups.items():
        users = Counter(user_of_event[m["event_id"]] for m in members if m["is_event_face"])
        n_events = sum(users.values())
        top_uid, top_n = users.most_common(1)[0] if users else (None, 0)
        out.append(
            {
                "cluster_id": cid,
                "size": len(members),
                "n_events": n_events,
                "n_users": len(users),
                "top_uid": top_uid,
                "top_share": round(top_n / n_events, 4) if n_events else None,
            }
        )
    return out


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95 % Wilson score interval for a proportion k/n."""
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)


def accuracy_report(
    verdicts: list[str],
    cases: list[dict[str, Any]],
    face_labels: list[dict[str, Any]],
    recorded_people_days: int,
) -> dict[str, Any]:
    """Precision / FAR from human verdicts; FRR (and recall) from offline evidence, confirmed by labels.

    FAR here is the false-accept share among recorded visits (wrong person / decided);
    FRR is missed person-days over (recorded + missed) person-days, where a missed
    person-day is a clear gallery match in a frame with no visit for that person
    near that time. 'confirmed' uses only faces a reviewer labelled missed_user.
    """
    v = Counter(verdicts)
    decided = v["correct"] + v["wrong_person"]
    missed_cases = [c for c in cases if c["kind"] == "missed"]
    missed_pd = {(c["day"], c["detail"]["matched_uid"]) for c in missed_cases}
    labelled = Counter(lab["label"] for lab in face_labels)
    confirmed = labelled["missed_user"]
    labelled_missed = sum(1 for lab in face_labels if lab.get("case_kind") == "missed")

    def frr(missed: int) -> float | None:
        denom = recorded_people_days + missed
        return round(missed / denom, 4) if denom else None

    est = frr(len(missed_pd))
    return {
        "verdicts": dict(v),
        "reviewed": sum(v.values()),
        "precision": round(v["correct"] / decided, 4) if decided else None,
        "precision_ci95": wilson(v["correct"], decided),
        "far": round(v["wrong_person"] / decided, 4) if decided else None,
        "far_ci95": wilson(v["wrong_person"], decided),
        "recorded_person_days": recorded_people_days,
        "missed_person_days_estimated": len(missed_pd),
        "frr_estimated": est,
        "recall_estimated": round(1 - est, 4) if est is not None else None,
        "missed_cases_labelled": labelled_missed,
        "missed_confirmed": confirmed,
        "missed_confirmed_share": round(confirmed / labelled_missed, 4)
        if labelled_missed
        else None,
        "cases": dict(Counter(c["kind"] for c in cases)),
        "face_labels": dict(labelled),
    }
