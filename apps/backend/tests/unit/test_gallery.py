"""Unit tests: enrollment gallery similarity (analysis.gallery)."""

from __future__ import annotations

import json

import numpy as np
import pytest

from analysis import gallery


def _unit(
    rng: np.random.Generator, base: np.ndarray | None = None, noise: float = 0.0
) -> np.ndarray:
    v = (
        rng.normal(size=512).astype(np.float32)
        if base is None
        else base + noise * rng.normal(size=512)
    )
    return (v / np.linalg.norm(v)).astype(np.float32)


@pytest.fixture
def setup(tmp_path):
    rng = np.random.default_rng(7)
    shared = _unit(rng)
    lookalike = _unit(rng)
    vecs = [
        _unit(rng),  # uid 10: alone
        shared,  # uid 11: same photo as 12
        shared.copy(),  # uid 12
        lookalike,  # uid 13: look-alike of 14
        _unit(rng, lookalike, noise=0.05),  # uid 14, cosine ~0.5-0.8
        _unit(rng),  # uid 15: alone
    ]
    uids = [10, 11, 12, 13, 14, 15]
    ref = tmp_path / "reference"
    ref.mkdir()
    (ref / "11.jpg").write_bytes(b"same-bytes")
    (ref / "12.jpg").write_bytes(b"same-bytes")
    (ref / "13.jpg").write_bytes(b"photo-13")
    (ref / "14.jpg").write_bytes(b"photo-14")
    return np.stack(vecs), uids, ref


def test_groups_identical_and_lookalike(setup) -> None:
    g, uids, ref = setup
    summary, m = gallery.compute(g, uids, ref)
    groups = {tuple(sorted(x["members"])): x for x in summary["groups"]}
    assert set(groups) == {(11, 12), (13, 14)}
    assert groups[(11, 12)]["identical"] and groups[(11, 12)]["same_photo_file"]
    assert not groups[(13, 14)]["identical"] and not groups[(13, 14)]["same_photo_file"]
    assert 0.45 <= groups[(13, 14)]["max_sim"] < 0.90
    assert summary["stats"]["pairs_identical"] == 1
    assert summary["stats"]["pairs_lookalike"] == 2
    assert summary["stats"]["users_in_groups"] == 4


def test_order_puts_groups_first_and_matrix_follows_order(setup) -> None:
    g, uids, ref = setup
    summary, m = gallery.compute(g, uids, ref)
    order = summary["order"]
    assert sorted(order) == uids
    assert set(order[:4]) == {11, 12, 13, 14}
    assert m.shape == (6, 6)
    pos = {u: i for i, u in enumerate(order)}
    assert m[pos[11], pos[12]] == pytest.approx(1.0, abs=1e-5)
    assert np.allclose(np.diag(m), 1.0, atol=1e-5)


def test_no_reference_dir_means_unknown_photo_identity(setup) -> None:
    g, uids, _ = setup
    summary, _ = gallery.compute(g, uids, None)
    assert all(not x["same_photo_file"] for x in summary["groups"])


def test_write_files(setup, tmp_path) -> None:
    pytest.importorskip("cv2")
    g, uids, ref = setup
    out = tmp_path / "out"
    out.mkdir()
    gallery.write(g, uids, out, ref)
    data = json.loads((out / "gallery-sim.json").read_text())
    assert data["n"] == 6
    raw = np.frombuffer((out / "gallery-sim.f16").read_bytes(), dtype="<f2").reshape(6, 6)
    pos = {u: i for i, u in enumerate(data["order"])}
    assert float(raw[pos[11], pos[12]]) == pytest.approx(1.0, abs=1e-3)
    assert (out / "gallery-sim.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert not list(out.glob("*.tmp"))
