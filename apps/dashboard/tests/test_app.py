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
    # a nightly-job kind without nightly data is still 503; "all" still serves the live-DB vote cases
    assert c.get("/api/suspicious?kind=low_margin").status_code == 503
    r = c.get("/api/suspicious")
    assert r.status_code == 200 and r.json() == {"counts": {}, "cases": []}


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
    monkeypatch.setattr(dash, "_login_fails", {})
    monkeypatch.setattr(dash, "_login_fails_all", dash.deque())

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


# ── RPT-6 §12: quick review, vote cases, person page, photo flags ──


@pytest.fixture
def metrics(client):
    """Production DB with event_metrics as after migration 20261217_0010 and three more visits."""
    c, prod, data = client
    con = sqlite3.connect(prod)
    con.executescript(
        """
        CREATE TABLE event_metrics (event_id TEXT PRIMARY KEY, bbox_x INTEGER, bbox_y INTEGER, bbox_w INTEGER,
            bbox_h INTEGER, face_px INTEGER, frontality REAL, detection_score REAL, similarity REAL, margin REAL,
            track_frames INTEGER, track_seconds REAL, recognized_frames INTEGER, sim_min REAL, sim_max REAL,
            sim_avg REAL, faces_in_frame INTEGER, frame_brightness REAL, snapshot_path TEXT,
            votes INTEGER, vote_users INTEGER, first_user_id INTEGER);
        INSERT INTO recognition_events VALUES ('q1', 1, 'Ali Valiyev', 'student', '2026-12-05T09:00:00Z', 1, 0.7, '/storage/snapshots/a.jpg', 'synced');
        INSERT INTO recognition_events VALUES ('q2', 2, 'Vali Aliyev', 'student', '2026-12-05T09:05:00Z', 1, 0.5, '/storage/snapshots/b.jpg', 'synced');
        INSERT INTO recognition_events VALUES ('q3', 2, 'Vali Aliyev', 'student', '2026-12-05T09:10:00Z', 1, 0.8, '/storage/snapshots/c.jpg', 'synced');
        INSERT INTO event_metrics (event_id, bbox_x, bbox_y, bbox_w, bbox_h, face_px, similarity, margin, votes, vote_users, first_user_id)
            VALUES ('q1', 1, 2, 60, 70, 60, 0.70, 0.20, 5, 1, 1),
                   ('q2', 1, 2, 60, 70, 60, 0.50, 0.20, 3, 2, 2),
                   ('q3', 1, 2, 60, 70, 60, 0.80, 0.15, 4, 2, 1);
        """
    )
    con.commit()
    con.close()
    return c, prod, data


def test_quick_lists_only_confident_unreviewed_cases(metrics) -> None:
    c, _, _ = metrics
    r = c.get("/api/quick?day=2026-12-05").json()
    assert [i["id"] for i in r["items"]] == ["q1", "q3"]  # q2 is below the similarity floor
    assert r["remaining"] == 2 and r["min_sim"] == 0.55


def test_bulk_confirms_but_never_overwrites(metrics) -> None:
    c, prod, _ = metrics
    sqlite3.connect(prod).execute(
        "INSERT INTO review_verdicts VALUES ('v9', 'q3', 'wrong_person', 1, 'r', NULL, 'x')"
    ).connection.commit()
    r = c.post(
        "/api/verdicts/bulk", json={"event_ids": ["q1", "q3", "nope", "q1"], "reviewer": "ali"}
    ).json()
    assert r == {"saved": 1, "skipped": 2}
    rows = dict(
        sqlite3.connect(prod).execute("SELECT event_id, verdict FROM review_verdicts").fetchall()
    )
    assert rows["q1"] == "correct" and rows["q3"] == "wrong_person"
    assert (
        c.post(
            "/api/verdicts/bulk", json={"event_ids": ["q2"], "verdict": "wrong_person"}
        ).status_code
        == 422
    )
    assert (
        c.post("/api/verdicts/bulk", json={"event_ids": [f"e{i}" for i in range(51)]}).status_code
        == 422
    )


def test_vote_changed_cases_come_from_the_live_db(metrics) -> None:
    c, _, _ = metrics
    r = c.get("/api/suspicious?kind=vote_changed").json()
    assert [x["event_id"] for x in r["cases"]] == ["q3"]
    case = r["cases"][0]
    assert case["detail"]["other_uid"] == 1 and case["user_id"] == 2
    assert case["names"]["1"] == "Ali Valiyev"
    everything = c.get("/api/suspicious?only=all").json()
    assert everything["counts"]["vote_changed"] == 1 and "missed" in everything["counts"]


def test_vote_changed_without_new_columns_is_empty(client) -> None:
    c, _, _ = client
    assert c.get("/api/suspicious?kind=vote_changed").json()["cases"] == []


def test_person_page(metrics, gallery_files) -> None:
    c, data, summary = gallery_files
    (data / "gallery-sim.json").write_text(json.dumps(summary), encoding="utf-8")
    r = c.get("/api/person/2").json()
    assert r["person"]["full_name"] == "Vali Aliyev"
    assert r["visits_total"] == 2 and [v["id"] for v in r["visits"]] == ["q3", "q2"]
    assert r["trend"] == [{"day": "2026-12-05", "n": 2, "avg": 0.65, "min": 0.5}]
    assert [(x["id"], x["sim"]) for x in r["lookalikes"]] == [(1, 0.97)]
    assert c.get("/api/person/999").status_code == 404


def test_photo_flags_manual_and_from_gallery_with_csv(gallery_files) -> None:
    c, data, summary = gallery_files
    assert c.post(
        "/api/photo-flag", json={"user_id": 1, "reason": "poor_quality", "note": "xira"}
    ).json() == {"ok": True}
    assert c.post("/api/photo-flag", json={"user_id": 1, "reason": "nonsense"}).status_code == 422
    assert c.post("/api/photo-flag", json={"user_id": 999, "reason": "other"}).status_code == 404
    (data / "gallery-sim.json").write_text(json.dumps(summary), encoding="utf-8")
    rows = c.get("/api/photo-flags").json()
    assert [(r["user_id"], r["source"]) for r in rows] == [
        (1, "manual"),
        (2, "gallery"),
    ]  # 1 not listed twice
    csv_text = c.get("/api/photo-flags.csv").text
    assert csv_text.startswith("\ufeffsammu_user_id,id,full_name,reason")
    assert "Ali Valiyev,sifatsiz rasm,manual,xira" in csv_text and "Vali Aliyev" in csv_text
    assert c.get("/api/person/1").json()["photo_flag"]["reason"] == "poor_quality"
    c.delete("/api/photo-flag/1")
    assert [r["source"] for r in c.get("/api/photo-flags").json()] == ["gallery", "gallery"]


def test_quick_excludes_cards_flagged_as_wrong(metrics) -> None:
    c, _, _ = metrics
    r = c.get("/api/quick?day=2026-12-05&exclude=q1").json()
    assert [i["id"] for i in r["items"]] == ["q3"] and r["remaining"] == 1


# ── public exposure (RPT-6 14.6) ──


def test_spoofed_cf_header_from_outside_does_not_dodge_the_lock(secured) -> None:
    # TestClient connects as "testclient", not loopback: a CF-Connecting-IP it sends is ignored,
    # so rotating the header does not give an attacker a fresh budget
    for i in range(dash.LOGIN_MAX_FAILS):
        secured.post(
            "/api/login",
            json={"username": "review", "password": "bad"},
            headers={"CF-Connecting-IP": f"203.0.113.{i}"},
        )
    r = secured.post("/api/login", json={"username": "review", "password": "s3cret"})
    assert r.status_code == 429


def test_client_ip_trusts_cf_header_only_from_loopback() -> None:
    from types import SimpleNamespace

    def req(host, hdr):
        return SimpleNamespace(client=SimpleNamespace(host=host), headers=hdr)

    assert dash.client_ip(req("127.0.0.1", {"cf-connecting-ip": "203.0.113.7"})) == "203.0.113.7"
    assert dash.client_ip(req("10.0.0.5", {"cf-connecting-ip": "203.0.113.7"})) == "10.0.0.5"
    assert dash.client_ip(req("127.0.0.1", {})) == "127.0.0.1"


def test_other_clients_not_locked_and_total_cap(secured, monkeypatch) -> None:
    monkeypatch.setattr(dash, "client_ip", lambda request: request.headers.get("x-test-ip", "a"))
    for _ in range(dash.LOGIN_MAX_FAILS):
        secured.post(
            "/api/login", json={"username": "review", "password": "bad"}, headers={"x-test-ip": "a"}
        )
    assert (
        secured.post(
            "/api/login",
            json={"username": "review", "password": "s3cret"},
            headers={"x-test-ip": "a"},
        ).status_code
        == 429
    )
    assert (
        secured.post(
            "/api/login",
            json={"username": "review", "password": "s3cret"},
            headers={"x-test-ip": "b"},
        ).status_code
        == 200
    )
    monkeypatch.setattr(dash, "LOGIN_MAX_FAILS_TOTAL", 12)
    for ip in ("c", "d"):
        secured.post(
            "/api/login", json={"username": "review", "password": "bad"}, headers={"x-test-ip": ip}
        )
    assert (
        secured.post(
            "/api/login",
            json={"username": "review", "password": "s3cret"},
            headers={"x-test-ip": "e"},
        ).status_code
        == 429
    )


def test_security_headers_and_no_cdn_caching(secured) -> None:
    r = secured.get("/", headers={"X-Forwarded-Proto": "https"})
    h = {k.lower(): v for k, v in r.headers.items()}
    assert (
        h["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in h["content-security-policy"]
    )
    assert h["x-content-type-options"] == "nosniff" and "max-age" in h["strict-transport-security"]
    assert h["cache-control"] == "private, no-store"
    assert secured.get("/img/reference/1").headers["cache-control"].startswith("private")
    assert secured.get("/openapi.json").status_code in (401, 404)


def test_cross_site_post_is_refused(secured) -> None:
    r = secured.post(
        "/api/login",
        json={"username": "review", "password": "s3cret"},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    ok = secured.post(
        "/api/login",
        json={"username": "review", "password": "s3cret"},
        headers={"Origin": "http://testserver"},
    )
    assert ok.status_code == 200


def test_photo_flags_include_enrolment_duplicates(client) -> None:
    c, prod, _ = client
    con = sqlite3.connect(prod)
    con.execute(
        "CREATE TABLE app_state (key TEXT PRIMARY KEY, value TEXT NOT NULL, saved_at REAL NOT NULL)"
    )
    con.execute(
        "INSERT INTO app_state VALUES ('photo_dup:2', ?, 1797480000)",
        (json.dumps({"others": [{"user_id": 1, "sim": 0.97}], "notified": True}),),
    )
    con.commit()
    rows = c.get("/api/photo-flags").json()
    assert [(r["user_id"], r["source"]) for r in rows] == [(2, "enrollment")]
    assert "#1 (0.97)" in rows[0]["note"] and rows[0]["person"]["full_name"] == "Vali Aliyev"
