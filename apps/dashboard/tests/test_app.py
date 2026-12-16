"""Review dashboard API tests (run with apps/backend on PYTHONPATH for the analysis schema)."""

from __future__ import annotations

import json
import sqlite3
import struct

import pytest
from fastapi.testclient import TestClient

import app as dash
from analysis import store


@pytest.fixture
def client(tmp_path, monkeypatch):
    prod = tmp_path / "prod.db"
    c = sqlite3.connect(prod)
    c.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, is_active INTEGER);
        CREATE TABLE recognition_events (id TEXT PRIMARY KEY, user_id INTEGER, full_name TEXT, role TEXT,
            seen_at TEXT, camera_id INTEGER, confidence REAL, snapshot_url TEXT, status TEXT);
        CREATE TABLE review_verdicts (id TEXT PRIMARY KEY, event_id TEXT UNIQUE, verdict TEXT,
            actual_user_id INTEGER, reviewer TEXT, note TEXT, reviewed_at TEXT);
        INSERT INTO users VALUES (1, 'Ali Valiyev', 'student', 1), (2, 'Vali Aliyev', 'student', 1);
        INSERT INTO recognition_events VALUES ('e1', 1, 'Ali Valiyev', 'student', '2026-12-05T08:00:00Z', 1, 0.6, NULL, 'synced');
        INSERT INTO recognition_events VALUES ('e2', 1, 'Ali Valiyev', 'student', '2026-12-05T08:00:30Z', 1, 0.7, NULL, 'synced');
        INSERT INTO review_verdicts VALUES ('v1', 'e2', 'correct', NULL, 'r', NULL, '2026-12-06');
        """
    )
    c.commit()
    c.close()
    data = tmp_path / "review-data"
    store.init(data / "analysis.db")
    (data / "crops" / "2026-12-05").mkdir(parents=True)
    (data / "crops" / "2026-12-05" / "e1_1.jpg").write_bytes(b"\xff\xd8jpeg")
    (tmp_path / "secret.jpg").write_bytes(b"secret")
    with store.connect(data / "analysis.db") as a:
        for eid, sec in (("e1", "00"), ("e2", "30")):
            a.execute(
                "INSERT INTO frames (event_id, day, seen_at, camera_id, user_id) VALUES (?,?,?,1,1)",
                (eid, "2026-12-05", f"2026-12-05T08:00:{sec}Z"),
            )
        a.execute(
            "INSERT INTO faces (id, event_id, idx, emb, crop_rel) VALUES (10,'e1',1,x'00','2026-12-05/e1_1.jpg')"
        )
        a.execute(
            "INSERT INTO faces (id, event_id, idx, emb, crop_rel) VALUES (11,'e1',2,x'00','../../secret.jpg')"
        )
        cases = [
            ("missed", "e1", 10, 0.7, {"user_id": 1, "matched_uid": 2, "matched_sim": 0.7}),
            ("low_margin", "e1", None, 0.5, {"user_id": 1, "similarity": 0.5, "margin": 0.04}),
            ("duplicate", "e2", None, 0.9, {"user_id": 1, "previous_event": "e1", "gap_s": 30}),
        ]
        for kind, eid, fid, score, detail in cases:
            a.execute(
                "INSERT INTO suspicious (kind, day, event_id, face_id, score, detail) VALUES (?,?,?,?,?,?)",
                (kind, "2026-12-05", eid, fid, score, json.dumps(detail)),
            )
        a.execute("INSERT INTO clusters VALUES (10, 5), (11, 5)")
        a.execute(
            "INSERT INTO cluster_summary VALUES (5, 3, 2, 2, 1, 0.5, '2026-12-05', '2026-12-05')"
        )
        report = {"precision": 0.99, "far": 0.01, "frr_estimated": 0.02, "reviewed": 100}
        a.execute("INSERT INTO meta VALUES ('report', ?)", (json.dumps(report),))
        a.execute("INSERT INTO report_history VALUES ('2026-12-08', ?)", (json.dumps(report),))
    monkeypatch.setattr(dash, "DB_PATH", prod)
    monkeypatch.setattr(dash, "ANALYSIS_DB", data / "analysis.db")
    monkeypatch.setattr(dash, "CROPS_ROOT", (data / "crops").resolve())
    monkeypatch.setattr(dash, "DASH_PASS", "")
    return TestClient(dash.app), prod, data


def test_suspicious_queue_unreviewed_first_and_names(client) -> None:
    c, _, _ = client
    r = c.get("/api/suspicious").json()
    assert r["counts"] == {"missed": 1, "low_margin": 1, "duplicate": 1}
    # e2 already has a verdict, so its duplicate case is not in the unreviewed queue
    assert [x["kind"] for x in r["cases"]] == ["missed", "low_margin"]
    assert r["cases"][0]["names"]["2"] == "Vali Aliyev"
    reviewed = c.get("/api/suspicious?only=reviewed").json()["cases"]
    assert [(x["kind"], x["review"]) for x in reviewed] == [("duplicate", "correct")]


@pytest.fixture
def gallery_files(client, monkeypatch):
    c, _, data = client
    for name in ("JSON", "PNG", "F16"):
        monkeypatch.setattr(dash, f"GALLERY_{name}", data / f"gallery-sim.{name.lower()}")
    monkeypatch.setattr(dash, "REFERENCE_ROOT", (data / "reference").resolve())
    summary = {
        "generated_at": "2026-12-16 18:00:00",
        "n": 2,
        "order": [2, 1],
        "thresholds": {"lookalike": 0.45, "identical": 0.9},
        "stats": {"pairs": 1, "mean": 0.97},
        "groups": [
            {
                "members": [1, 2],
                "max_sim": 0.97,
                "min_pair_sim": 0.97,
                "identical": True,
                "same_photo_file": True,
            }
        ],
        "pairs": [{"a": 1, "b": 2, "sim": 0.97}],
    }
    return c, data, summary


def test_gallery_missing_is_503_not_500(gallery_files) -> None:
    c, _, _ = gallery_files
    assert c.get("/api/gallery").status_code == 503
    assert c.get("/api/gallery/cell?i=0&j=1").status_code == 503
    assert c.get("/img/gallery-heatmap.png").status_code == 404


def test_gallery_groups_carry_names_and_cell_lookup(gallery_files) -> None:
    c, data, summary = gallery_files
    (data / "gallery-sim.json").write_text(json.dumps(summary))
    (data / "gallery-sim.f16").write_bytes(struct.pack("<4e", 1.0, 0.97, 0.97, 1.0))
    g = c.get("/api/gallery").json()
    assert "order" not in g
    assert [p["full_name"] for p in g["groups"][0]["people"]] == ["Ali Valiyev", "Vali Aliyev"]
    assert all(p["has_reference"] is False for p in g["groups"][0]["people"])
    cell = c.get("/api/gallery/cell?i=0&j=1").json()
    assert cell["sim"] == pytest.approx(0.97, abs=1e-3)
    assert (cell["a"]["id"], cell["b"]["id"]) == (2, 1)  # matrix rows follow `order`
    assert c.get("/api/gallery/cell?i=2&j=0").status_code == 404
    assert c.get("/api/gallery/cell?i=-1&j=0").status_code == 422


def test_gallery_stale_matrix_is_refused(gallery_files) -> None:
    c, data, summary = gallery_files
    (data / "gallery-sim.json").write_text(json.dumps(summary))
    (data / "gallery-sim.f16").write_bytes(struct.pack("<2e", 1.0, 0.5))  # matrix of another size
    assert c.get("/api/gallery/cell?i=0&j=1").status_code == 503


def test_suspicious_rejects_bad_filters(client) -> None:
    c, _, _ = client
    assert c.get("/api/suspicious?kind=drop_table").status_code == 422
    assert c.get("/api/suspicious?day=2026-12-05%27--").status_code == 422


def test_face_label_lives_in_analysis_db_not_production(client) -> None:
    c, prod, data = client
    before = prod.read_bytes()
    assert (
        c.post("/api/face-label", json={"face_id": 10, "label": "missed_user"}).status_code == 422
    )
    assert c.post("/api/face-label", json={"face_id": 999, "label": "stranger"}).status_code == 404
    assert c.post("/api/face-label", json={"face_id": 10, "label": "bogus"}).status_code == 422
    ok = c.post(
        "/api/face-label",
        json={"face_id": 10, "label": "missed_user", "actual_user_id": 2, "reviewer": "x"},
    )
    assert ok.status_code == 200
    assert prod.read_bytes() == before
    with store.connect(data / "analysis.db", write=False) as a:
        assert a.execute("SELECT label, actual_user_id FROM face_labels").fetchone()[:] == (
            "missed_user",
            2,
        )
    assert [x["kind"] for x in c.get("/api/suspicious").json()["cases"]] == ["low_margin"]
    assert c.delete("/api/face-label/10").status_code == 200
    assert len(c.get("/api/suspicious").json()["cases"]) == 2


def test_face_crop_served_and_traversal_blocked(client) -> None:
    c, _, _ = client
    assert c.get("/img/face/10").content == b"\xff\xd8jpeg"
    assert c.get("/img/face/11").status_code == 404  # crop_rel points outside the crops folder
    assert c.get("/img/face/12345").status_code == 404


def test_clusters_and_detail(client) -> None:
    c, _, _ = client
    rows = c.get("/api/clusters").json()
    assert (
        rows[0]["cluster_id"] == 5
        and rows[0]["top_name"] == "Ali Valiyev"
        and rows[0]["sample_faces"] == [10, 11]
    )
    faces = c.get("/api/cluster/5").json()
    assert [f["face_id"] for f in faces] == [10, 11]


def test_report_and_missing_analysis(client, monkeypatch, tmp_path) -> None:
    c, _, _ = client
    r = c.get("/api/analysis/report").json()
    assert r["report"]["precision"] == 0.99 and r["history"][0]["day"] == "2026-12-08"
    monkeypatch.setattr(dash, "ANALYSIS_DB", tmp_path / "nope.db")
    assert c.get("/api/analysis/report").status_code == 503
    assert c.get("/api/suspicious").status_code == 503


def test_auth_required_when_password_set(client, monkeypatch) -> None:
    c, _, _ = client
    monkeypatch.setattr(dash, "DASH_PASS", "pw")
    assert c.get("/api/suspicious").status_code == 401
    assert c.get("/api/suspicious", auth=("review", "bad")).status_code == 401
    assert c.get("/api/suspicious", auth=("review", "pw")).status_code == 200


# ── sign-in form and session cookie (no Basic-auth popup) ─────────────────────


@pytest.fixture
def secured(client, monkeypatch):
    c, _, _ = client
    monkeypatch.setattr(dash, "DASH_USER", "review")
    monkeypatch.setattr(dash, "DASH_PASS", "s3cret")
    monkeypatch.setattr(dash, "_login_fails", dash.deque())

    async def no_wait(_s):
        return None

    monkeypatch.setattr(dash.asyncio, "sleep", no_wait)
    return c


def test_page_shows_sign_in_form_until_logged_in(secured) -> None:
    r = secured.get("/")
    assert (
        r.status_code == 200
        and 'autocomplete="current-password"' in r.text
        and "loadDays" not in r.text
    )
    api = secured.get("/api/suspicious")
    assert api.status_code == 401 and "www-authenticate" not in {k.lower() for k in api.headers}


def test_login_sets_session_and_unlocks_everything(secured) -> None:
    assert (
        secured.post("/api/login", json={"username": "review", "password": "nope"}).status_code
        == 401
    )
    assert (
        secured.post("/api/login", json={"username": "x", "password": "s3cret"}).status_code == 401
    )
    r = secured.post("/api/login", json={"username": "review", "password": "s3cret"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert secured.get("/api/suspicious").status_code == 200
    assert "loadDays" in secured.get("/").text
    assert secured.get("/api/me").json() == {"user": "review"}
    secured.post("/api/logout")
    assert secured.get("/api/suspicious").status_code == 401


def test_secure_cookie_behind_https_proxy(secured) -> None:
    r = secured.post(
        "/api/login",
        json={"username": "review", "password": "s3cret"},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert "secure" in r.headers["set-cookie"].lower()


def test_forged_or_expired_session_is_rejected(secured, monkeypatch) -> None:
    secured.cookies.set(dash.SESSION_COOKIE, "review|9999999999|deadbeef")
    assert secured.get("/api/suspicious").status_code == 401
    secured.cookies.set(dash.SESSION_COOKIE, dash._sign("review", int(dash.time.time()) - 5))
    assert secured.get("/api/suspicious").status_code == 401
    secured.cookies.set(dash.SESSION_COOKIE, dash._sign("review", int(dash.time.time()) + 60))
    assert secured.get("/api/suspicious").status_code == 200


def test_brute_force_lock(secured) -> None:
    for _ in range(dash.LOGIN_MAX_FAILS):
        assert (
            secured.post("/api/login", json={"username": "review", "password": "bad"}).status_code
            == 401
        )
    locked = secured.post("/api/login", json={"username": "review", "password": "s3cret"})
    assert locked.status_code == 429  # even the right password waits out the window


def test_basic_auth_still_works_for_scripts(secured) -> None:
    assert secured.get("/api/suspicious", auth=("review", "s3cret")).status_code == 200
    assert secured.get("/api/suspicious", auth=("review", "bad")).status_code == 401
