"""How alike the enrolled people are to each other.

Every active user's gallery embedding is compared with every other one. Two different
people should sit far apart (cosine well under AI_CONFIDENCE_THRESHOLD); a pair that
does not is either two look-alikes or, near 1.0, the same photo enrolled for two
people — then the recognition margin is zero and neither of them is ever recorded.

Writes into the review-data directory, read by the dashboard's "Galereya" tab:
    gallery-sim.json   order of users, stats, groups and pairs above the threshold
    gallery-sim.png    the full n x n matrix as a heatmap, rows/columns in that order
    gallery-sim.f16    the same matrix as little-endian float16, for exact cell lookup
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

LOOKALIKE = 0.45  # AI_CONFIDENCE_THRESHOLD: a stranger this close could be accepted
IDENTICAL = 0.90  # same photo (or same person) enrolled twice
LEVELS = 64  # heatmap colour steps; fewer levels keep the PNG small


def _photo_hash(reference_dir: Path | None, uid: int) -> str | None:
    if reference_dir is None:
        return None
    p = reference_dir / f"{uid}.jpg"
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def _components(n: int, pairs: list[tuple[int, int]]) -> list[list[int]]:
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in pairs:
        parent[find(a)] = find(b)
    groups: dict[int, list[int]] = {}
    for i in {x for p in pairs for x in p}:
        groups.setdefault(find(i), []).append(i)
    return [sorted(g) for g in groups.values()]


def compute(
    gallery: np.ndarray, uids: list[int], reference_dir: Path | None = None
) -> tuple[dict[str, Any], np.ndarray]:
    """Return (summary, matrix in display order). gallery rows must be L2-normalised."""
    n = len(uids)
    s = (gallery @ gallery.T).astype(np.float32)
    iu = np.triu_indices(n, k=1)
    p = s[iu]
    off = s.copy()
    np.fill_diagonal(off, -1.0)
    nn = off.max(axis=1) if n > 1 else np.zeros(n, np.float32)

    hit = p >= LOOKALIKE
    close = [(int(a), int(b)) for a, b in zip(iu[0][hit], iu[1][hit], strict=True)]
    comps = sorted(_components(n, close), key=lambda g: (-len(g), -float(off[np.ix_(g, g)].max())))
    hashes = {i: _photo_hash(reference_dir, uids[i]) for g in comps for i in g}
    groups = []
    for g in comps:
        sub = off[np.ix_(g, g)]
        hs = {hashes[i] for i in g}
        groups.append(
            {
                "members": [uids[i] for i in g],
                "max_sim": round(float(sub.max()), 4),
                "min_pair_sim": round(float(s[np.ix_(g, g)][np.triu_indices(len(g), 1)].min()), 4),
                "identical": bool(sub.max() >= IDENTICAL),
                "same_photo_file": len(hs) == 1 and None not in hs,
            }
        )

    in_group = [i for g in comps for i in g]
    seen = set(in_group)
    rest = sorted((i for i in range(n) if i not in seen), key=lambda i: -float(nn[i]))
    order = in_group + rest
    m = s[np.ix_(order, order)]

    q = np.quantile(p, [0.5, 0.9, 0.99, 0.999, 0.9999]) if p.size else np.zeros(5)
    summary: dict[str, Any] = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        "n": n,
        "order": [uids[i] for i in order],
        "thresholds": {"lookalike": LOOKALIKE, "identical": IDENTICAL},
        "stats": {
            "pairs": int(p.size),
            "mean": round(float(p.mean()), 4) if p.size else None,
            "p50": round(float(q[0]), 4),
            "p90": round(float(q[1]), 4),
            "p99": round(float(q[2]), 4),
            "p999": round(float(q[3]), 4),
            "p9999": round(float(q[4]), 4),
            "max": round(float(p.max()), 4) if p.size else None,
            "pairs_lookalike": int(hit.sum()),
            "pairs_identical": int((p >= IDENTICAL).sum()),
            "users_in_groups": len(in_group),
            "nn_median": round(float(np.median(nn)), 4) if n else None,
        },
        "groups": groups,
        "pairs": [
            {"a": uids[a], "b": uids[b], "sim": round(float(s[a, b]), 4)}
            for a, b in sorted(close, key=lambda ab: -float(s[ab]))
        ],
    }
    return summary, m


def _heatmap_png(m: np.ndarray) -> bytes:
    import cv2

    q = np.round(np.clip(m, 0.0, 1.0) * (LEVELS - 1)) * (255 / (LEVELS - 1))
    img = cv2.applyColorMap(q.astype(np.uint8), cv2.COLORMAP_INFERNO)
    ok, buf = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    if not ok:
        raise RuntimeError("PNG encode failed")
    return bytes(buf)


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write(
    gallery: np.ndarray, uids: list[int], out: Path, reference_dir: Path | None
) -> dict[str, Any]:
    summary, m = compute(gallery, uids, reference_dir)
    _atomic_write(out / "gallery-sim.f16", m.astype("<f2").tobytes())
    _atomic_write(out / "gallery-sim.png", _heatmap_png(m))
    _atomic_write(out / "gallery-sim.json", json.dumps(summary).encode())
    return summary
