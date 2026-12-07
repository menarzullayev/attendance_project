"""Unit tests: offline accuracy analysis (decision 0001.A7)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from analysis import rules, run, store

T = rules.Thresholds()


def unit(seed: int, base: np.ndarray | None = None, noise: float = 0.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    v = (
        rng.normal(size=512).astype(np.float32)
        if base is None
        else base + noise * rng.normal(size=512).astype(np.float32)
    )
    return rules.normalise(v)


def ev(
    eid: str,
    ts: float,
    uid: int,
    cam: int = 1,
    sim: float = 0.7,
    margin: float = 0.3,
    day: str = "2026-12-01",
) -> dict:
    return {
        "event_id": eid,
        "ts": ts,
        "user_id": uid,
        "camera_id": cam,
        "similarity": sim,
        "margin": margin,
        "day": day,
    }


def face(
    fid: int,
    eid: str,
    emb: np.ndarray,
    is_event: bool,
    top1=(None, 0.0),
    top2=(None, 0.0),
    own=None,
    px=80,
    front=0.5,
) -> dict:
    return {
        "id": fid,
        "event_id": eid,
        "emb": emb,
        "is_event_face": int(is_event),
        "face_px": px,
        "frontality": front,
        "top1_uid": top1[0],
        "top1_sim": top1[1],
        "top2_uid": top2[0],
        "top2_sim": top2[1],
        "event_user_sim": own,
    }


def kinds(cases: list[dict]) -> list[str]:
    return sorted(c["kind"] for c in cases)


class TestBasics:
    def test_match_gallery_top1_top2(self) -> None:
        a, b, c = unit(1), unit(2), unit(3)
        g = np.stack([a, b, c])
        q = rules.normalise(a + 0.1 * b)
        ((t1, s1, t2, s2),) = rules.match_gallery(q[None, :], g, [10, 20, 30])
        assert (t1, t2) == (10, 20) and s1 > s2

    def test_match_gallery_empty(self) -> None:
        assert rules.match_gallery(unit(1)[None, :], np.zeros((0, 512), np.float32), []) == [
            (None, 0.0, None, 0.0)
        ]

    def test_pick_event_face_by_iou(self) -> None:
        boxes = [(0, 0, 50, 50), (100, 100, 60, 60)]
        assert rules.pick_event_face(boxes, (105, 102, 58, 60)) == 1
        assert rules.pick_event_face(boxes, (400, 400, 30, 30)) is None
        assert rules.pick_event_face(boxes, None) is None

    def test_cluster_groups_same_person(self) -> None:
        a, b = unit(1), unit(2)
        embs = rules.normalise(
            np.stack([a, unit(5, a, 0.02), unit(6, a, 0.02), b, unit(7, b, 0.02)])
        )
        labels = rules.cluster(embs, 0.6, block=2)  # small block exercises the blockwise path
        assert labels[0] == labels[1] == labels[2] != labels[3] == labels[4]

    def test_wilson(self) -> None:
        lo, hi = rules.wilson(1040, 1049)
        assert lo < 1040 / 1049 < hi
        assert rules.wilson(0, 0) is None


class TestSuspicious:
    def test_thin_evidence_needs_close_runner_up_and_low_similarity(self) -> None:
        evs = [
            ev("e1", 0, 1, sim=0.48, margin=0.06),  # both thin: flagged
            ev("e2", 10_000, 2, sim=0.47, margin=0.30),  # clear runner-up gap: not flagged
            ev("e3", 20_000, 3, sim=0.70, margin=0.05),  # strong match: not flagged
            ev("e4", 30_000, 4),
        ]
        cases = rules.find_suspicious(evs, [], {}, T)
        assert [(c["kind"], c["event_id"]) for c in cases] == [("low_margin", "e1")]

    def test_likely_wrong_person(self) -> None:
        e = ev("e1", 0, uid=1)
        f = face(1, "e1", unit(1), True, top1=(2, 0.70), own=0.55)
        cases = rules.find_suspicious([e], [f], {}, T)
        assert kinds(cases) == ["likely_wrong_person"]
        assert cases[0]["detail"]["offline_uid"] == 2
        f_ok = face(1, "e1", unit(1), True, top1=(2, 0.56), own=0.55)  # gap below 0.03
        assert rules.find_suspicious([e], [f_ok], {}, T) == []

    def test_duplicate_same_user_same_camera(self) -> None:
        cases = rules.find_suspicious(
            # e5 comes 400 s after e3: outside the 300 s window
            [
                ev("e1", 0, 1),
                ev("e2", 290, 1),
                ev("e3", 2000, 1),
                ev("e4", 2100, 1, cam=2),
                ev("e5", 2400, 1),
            ],
            [],
            {},
            T,
        )
        assert [(c["kind"], c["event_id"]) for c in cases] == [("duplicate", "e2")]

    def test_broken_track_one_face_two_identities(self) -> None:
        a = unit(1)
        evs = [ev("e1", 0, 1), ev("e2", 30, 2)]
        fs = [
            face(1, "e1", a, True, top1=(1, 0.7), own=0.7),
            face(2, "e2", unit(9, a, 0.02), True, top1=(2, 0.7), own=0.7),
        ]
        cases = rules.find_suspicious(evs, fs, {}, T)
        assert kinds(cases) == ["broken_track"]
        evs_far = [ev("e1", 0, 1), ev("e2", 500, 2)]
        assert rules.find_suspicious(evs_far, fs, {}, T) == []

    def test_missed_person_in_frame(self) -> None:
        evs = [ev("e1", 1000, 1)]
        bystander = face(2, "e1", unit(2), False, top1=(7, 0.62), top2=(8, 0.30))
        cases = rules.find_suspicious(evs, [face(1, "e1", unit(1), True), bystander], {}, T)
        assert [(c["kind"], c["detail"]["matched_uid"]) for c in cases] == [("missed", 7)]
        # user 7 was recorded a minute later: not missed
        assert kinds(rules.find_suspicious([*evs, ev("e2", 1060, 7)], [bystander], {}, T)) == []

    def test_missed_needs_clear_match_and_gates(self) -> None:
        evs = [ev("e1", 1000, 1)]
        weak = face(2, "e1", unit(2), False, top1=(7, 0.50), top2=(8, 0.30))  # below missed_sim
        close = face(3, "e1", unit(3), False, top1=(7, 0.60), top2=(8, 0.57))  # margin too small
        tiny = face(4, "e1", unit(4), False, top1=(7, 0.70), top2=(8, 0.1), px=30)  # gated out
        assert rules.find_suspicious(evs, [weak, close, tiny], {}, T) == []

    def test_unknown_face_once_per_repeat_visitor(self) -> None:
        evs = [ev("e1", 0, 1), ev("e2", 5000, 1), ev("e3", 9000, 1)]
        fs = [
            face(2, "e1", unit(2), False, top1=(9, 0.20)),
            face(3, "e2", unit(3), False, top1=(9, 0.25)),
            face(4, "e3", unit(4), False, top1=(9, 0.22)),
        ]
        # seen three times (one cluster): one case for the person, with the count
        cases = [
            c
            for c in rules.find_suspicious(evs, fs, {2: 77, 3: 77, 4: 77}, T)
            if c["kind"] == "unknown_face"
        ]
        assert len(cases) == 1 and cases[0]["detail"]["sightings"] == 3
        # a one-off passer-by and a pair are noise, not cases
        assert "unknown_face" not in kinds(rules.find_suspicious(evs, fs, {2: 77, 3: 77, 4: 78}, T))

    def test_unknown_face_needs_a_clear_face(self) -> None:
        evs = [ev(f"e{i}", i * 5000, 1) for i in range(3)]
        blurry = [
            face(10 + i, f"e{i}", unit(10 + i), False, top1=(9, 0.2), px=50) for i in range(3)
        ]
        assert rules.find_suspicious(evs, blurry, {10: 1, 11: 1, 12: 1}, T) == []


class TestReport:
    def test_precision_far_frr(self) -> None:
        cases = [
            {"kind": "missed", "day": "d1", "detail": {"matched_uid": 5}},
            {
                "kind": "missed",
                "day": "d1",
                "detail": {"matched_uid": 5},
            },  # same person-day counts once
            {"kind": "missed", "day": "d2", "detail": {"matched_uid": 6}},
            {"kind": "low_margin", "day": "d1", "detail": {}},
        ]
        labels = [
            {"label": "missed_user", "case_kind": "missed"},
            {"label": "stranger", "case_kind": "missed"},
        ]
        r = rules.accuracy_report(
            ["correct"] * 18 + ["wrong_person"] * 2 + ["unsure"],
            cases,
            labels,
            recorded_people_days=98,
        )
        assert r["precision"] == 0.9 and r["far"] == 0.1
        assert (
            r["missed_person_days_estimated"] == 2
            and r["frr_estimated"] == 0.02
            and r["recall_estimated"] == 0.98
        )
        assert r["missed_confirmed"] == 1 and r["missed_confirmed_share"] == 0.5
        assert r["cases"] == {"missed": 3, "low_margin": 1}

    def test_empty(self) -> None:
        r = rules.accuracy_report([], [], [], 0)
        assert r["precision"] is None and r["frr_estimated"] is None


def test_purge_removes_old_frames_faces_labels_and_crops(tmp_path) -> None:
    db = tmp_path / "a.db"
    store.init(db)
    crops = tmp_path / "crops"
    for day in ("2026-10-01", "2026-12-01"):
        (crops / day).mkdir(parents=True)
        (crops / day / "x_0.jpg").write_bytes(b"j")
    with store.connect(db) as c:
        for day, eid in (("2026-10-01", "old"), ("2026-12-01", "new")):
            c.execute(
                "INSERT INTO frames (event_id, day, seen_at, camera_id) VALUES (?,?,?,1)",
                (eid, day, day),
            )
            c.execute(
                "INSERT INTO faces (event_id, idx, emb, crop_rel) VALUES (?,0,x'00',?)",
                (eid, f"{day}/x_0.jpg"),
            )
        c.execute("INSERT INTO face_labels (face_id, label, reviewer) VALUES (1,'stranger','r')")
    with store.connect(db) as c:
        assert store.purge_before(c, "2026-11-08", crops) == 1
    with store.connect(db) as c:
        assert [r[0] for r in c.execute("SELECT event_id FROM faces")] == ["new"]
        assert c.execute("SELECT COUNT(*) FROM face_labels").fetchone()[0] == 0
    assert not (crops / "2026-10-01").exists() and (crops / "2026-12-01" / "x_0.jpg").exists()


# ── whole job, with a fake pipeline (no models, no GPU) ──────────────────────


@pytest.fixture
def prod(tmp_path, monkeypatch):
    """A production-shaped DB, snapshots and env; returns (out_dir, gallery vectors)."""
    import cv2

    home = tmp_path / "home"
    snaps = home / "data" / "snapshots" / "2026-12-05" / "cam-1"
    snaps.mkdir(parents=True)
    db = home / "data" / "attendance-in.db"
    g = {1: unit(101), 2: unit(102), 3: unit(103)}
    c = sqlite3.connect(db)
    c.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY, full_name TEXT, is_active INTEGER, embedding BLOB);
        CREATE TABLE recognition_events (id TEXT PRIMARY KEY, user_id INTEGER, full_name TEXT, seen_at TEXT,
            camera_id INTEGER, snapshot_url TEXT);
        CREATE TABLE event_metrics (event_id TEXT PRIMARY KEY, bbox_x INT, bbox_y INT, bbox_w INT, bbox_h INT,
            similarity REAL, margin REAL);
        CREATE TABLE review_verdicts (event_id TEXT, verdict TEXT);
        """
    )
    for uid, v in g.items():
        c.execute("INSERT INTO users VALUES (?,?,1,?)", (uid, f"User {uid}", v.tobytes()))
    for i, (uid, sim, margin) in enumerate([(1, 0.80, 0.40), (1, 0.70, 0.30), (2, 0.48, 0.06)]):
        eid = f"e{i}"
        rel = f"2026-12-05/cam-1/{eid}.jpg"
        cv2.imwrite(str(home / "data" / "snapshots" / rel), np.full((200, 300, 3), 128, np.uint8))
        c.execute(
            "INSERT INTO recognition_events VALUES (?,?,?,?,1,?)",
            (
                eid,
                uid,
                f"User {uid}",
                f"2026-12-05T08:00:{i * 20:02d}Z",
                f"/storage/snapshots/{rel}",
            ),
        )
        c.execute("INSERT INTO event_metrics VALUES (?,10,10,60,60,?,?)", (eid, sim, margin))
    c.execute("INSERT INTO review_verdicts VALUES ('e0','correct')")
    c.commit()
    c.close()
    monkeypatch.setenv("ATTENDANCE_HOME", str(home))
    monkeypatch.setenv("ATTENDANCE_ENV_FILE", str(home / "none.env"))
    monkeypatch.setenv("DB_PATH", str(db))
    monkeypatch.setenv("STORAGE_LOCAL_PATH", str(home / "data" / "snapshots"))
    monkeypatch.setenv("AI_MIN_FACE_PX", "48")
    monkeypatch.setenv("AI_MIN_FACE_FRONTALITY", "0.2")
    from config.settings import get_settings

    get_settings.cache_clear()

    class FakePipeline:
        """Every frame: the event face (user 1's face) plus a bystander who is user 3."""

        def analyze(self, frame):
            mk = lambda x, emb: SimpleNamespace(  # noqa: E731
                bbox=SimpleNamespace(x=x, y=10, w=60, h=60),
                detection_score=0.9,
                frontality=0.6,
                embedding=emb,
            )
            return [mk(10, unit(201, g[1], 0.01)), mk(150, unit(202, g[3], 0.01))]

    monkeypatch.setattr("pipeline.face_pipeline.FacePipeline", FakePipeline)
    yield tmp_path / "out"
    get_settings.cache_clear()


def test_job_end_to_end(prod, monkeypatch) -> None:
    monkeypatch.setattr(run, "datetime", _FrozenDatetime)
    assert run.main(["--out", str(prod)]) == 0
    db = prod / "analysis.db"
    with store.connect(db, write=False) as c:
        assert c.execute("SELECT COUNT(*) FROM frames").fetchone()[0] == 3
        assert c.execute("SELECT COUNT(*) FROM faces WHERE is_event_face = 1").fetchone()[0] == 3
        top = {
            r[0]: r[1]
            for r in c.execute("SELECT event_id, top1_uid FROM faces WHERE is_event_face = 1")
        }
        assert top == {"e0": 1, "e1": 1, "e2": 1}
        found = sorted(
            (r["kind"], r["event_id"]) for r in c.execute("SELECT kind, event_id FROM suspicious")
        )
        report = json.loads(c.execute("SELECT value FROM meta WHERE key='report'").fetchone()[0])
    # e1: same user 20 s after e0 (duplicate); e2: thin margin, and its face is really user 1 (wrong person);
    # user 3 stands in every frame but was never recorded (missed, once per 2-minute bucket)
    assert (
        ("duplicate", "e1") in found
        and ("low_margin", "e2") in found
        and ("likely_wrong_person", "e2") in found
    )
    assert [k for k, _ in found].count("missed") == 1
    assert report["precision"] == 1.0 and report["missed_person_days_estimated"] == 1
    assert report["thresholds"]["min_face_px"] == 48  # production gate kept for the rules
    assert len(list((prod / "crops").rglob("*.jpg"))) == 6
    # second run: nothing new to extract, results rebuilt the same
    assert run.main(["--out", str(prod)]) == 0
    with store.connect(db, write=False) as c:
        assert c.execute("SELECT COUNT(*) FROM faces").fetchone()[0] == 6
        assert (
            sorted(
                (r["kind"], r["event_id"])
                for r in c.execute("SELECT kind, event_id FROM suspicious")
            )
            == found
        )


def test_job_never_writes_production_db(prod, monkeypatch) -> None:
    monkeypatch.setattr(run, "datetime", _FrozenDatetime)
    prod_db = Path(prod).parent / "home" / "data" / "attendance-in.db"
    before = prod_db.read_bytes()
    run.main(["--out", str(prod)])
    assert prod_db.read_bytes() == before


class _FrozenDatetime(run.datetime):  # type: ignore[misc,name-defined]
    @classmethod
    def now(cls, tz=None):  # the fixture data is from 2026-12-05
        return run.datetime(2026, 12, 8, 3, 0, tzinfo=tz)
