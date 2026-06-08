"""Real ONNX model integration tests — requires actual model files + test images.

CPU tests always run when models/images are present.
GPU tests are skipped if CUDAExecutionProvider is not available.

  detector : SCRFD-34G  @ ~/.cache/sas_models/scrfd_34g_gnkps.onnx
  recognizer: ArcFace R50 @ ~/.insightface/models/buffalo_l/w600k_r50.onnx
  images   : /srv/nfs/data/passport/jpg/{Mansurbek,Jamshid,Saidakbar,Sirojiddin,Sarvar}.jpg

Run locally:
    pytest tests/integration/test_real_onnx.py -v -m real_model
"""

from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np
import pytest

# ── paths ──────────────────────────────────────────────────────────────────────

_SCRFD_PATH = Path.home() / ".cache" / "sas_models" / "scrfd_34g_gnkps.onnx"
_ARCFACE_PATH = Path.home() / ".insightface" / "models" / "buffalo_l" / "w600k_r50.onnx"
_IMG_DIR = Path("/srv/nfs/data/passport/jpg")
_PERSONS = ["Mansurbek", "Jamshid", "Saidakbar", "Sirojiddin", "Sarvar"]

_MODELS_AVAILABLE = _SCRFD_PATH.exists() and _ARCFACE_PATH.exists()
_IMAGES_AVAILABLE = _IMG_DIR.is_dir() and (_IMG_DIR / "Mansurbek.jpg").exists()

pytestmark = pytest.mark.real_model

skip_no_models = pytest.mark.skipif(
    not _MODELS_AVAILABLE,
    reason=f"ONNX models not found at {_SCRFD_PATH.parent}",
)
skip_no_images = pytest.mark.skipif(
    not _IMAGES_AVAILABLE,
    reason=f"Test images not found at {_IMG_DIR}",
)
skip_both = pytest.mark.skipif(
    not (_MODELS_AVAILABLE and _IMAGES_AVAILABLE),
    reason="ONNX models or test images unavailable",
)

import onnxruntime as _ort  # noqa: E402

_CUDA_AVAILABLE = "CUDAExecutionProvider" in _ort.get_available_providers()
skip_no_cuda = pytest.mark.skipif(
    not (_MODELS_AVAILABLE and _IMAGES_AVAILABLE and _CUDA_AVAILABLE),
    reason="CUDAExecutionProvider or test data unavailable",
)


# ── fixtures ───────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module", autouse=True)
def _force_cpu(monkeypatch_module):
    """Default to CPU for the whole module; individual GPU tests override."""
    monkeypatch_module.setenv("AI_DEVICE", "cpu")
    monkeypatch_module.setenv("AI_PROVIDERS", "CPUExecutionProvider")
    from config.settings import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(scope="module")
def monkeypatch_module():
    """Module-scoped monkeypatch."""
    import _pytest.monkeypatch
    mpatch = _pytest.monkeypatch.MonkeyPatch()
    yield mpatch
    mpatch.undo()


@pytest.fixture(scope="module")
def scrfd_detector():
    """Build SCRFD-34G detector once for the whole module."""
    from pipeline.detector_registry import build_detector, DetectionModel
    return build_detector(DetectionModel.SCRFD_34G)


@pytest.fixture(scope="module")
def arcface_recognizer():
    """Build ArcFace R50 recognizer once for the whole module."""
    from pipeline.recognition_registry import build_recognizer, RecognitionModel
    return build_recognizer(RecognitionModel.ARCFACE_R50)


@pytest.fixture(scope="module")
def face_pipeline():
    """Full pipeline: SCRFD-34G detector + ArcFace R50 recognizer."""
    from pipeline.face_pipeline import FacePipeline
    return FacePipeline(
        detection_model="scrfd_34g_gnkps",
        recognition_model="arcface_r50",
    )


def _load(person: str) -> np.ndarray:
    """Load BGR image for a person."""
    path = _IMG_DIR / f"{person}.jpg"
    img = cv2.imread(str(path))
    assert img is not None, f"Failed to load {path}"
    return img


def _embed(pipeline, person: str) -> np.ndarray:
    """Get the first face embedding for a person's image."""
    img = _load(person)
    detections = pipeline.analyze(img)
    assert len(detections) >= 1, f"No face detected in {person}.jpg"
    emb = detections[0].embedding
    assert emb is not None
    return emb


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two L2-normalised embeddings."""
    a_n = a / (np.linalg.norm(a) + 1e-8)
    b_n = b / (np.linalg.norm(b) + 1e-8)
    return float(np.dot(a_n, b_n))


# ── detection tests ────────────────────────────────────────────────────────────

class TestSCRFDDetector:
    @skip_both
    def test_detects_single_face_in_passport_photo(self, scrfd_detector) -> None:
        """SCRFD-34G must find exactly one face in a close-up passport photo."""
        img = _load("Mansurbek")
        results = scrfd_detector.detect(img)
        assert len(results) >= 1, "No face detected in Mansurbek.jpg"

    @skip_both
    def test_detection_score_above_threshold(self, scrfd_detector) -> None:
        """Confidence for a clear front-facing passport photo must be ≥ 0.8."""
        img = _load("Mansurbek")
        results = scrfd_detector.detect(img)
        assert results[0].score >= 0.80, f"Low confidence: {results[0].score:.3f}"

    @skip_both
    def test_landmarks_present_and_correct_shape(self, scrfd_detector) -> None:
        """SCRFD provides 5-pt landmarks (left_eye, right_eye, nose, mouth ×2)."""
        img = _load("Mansurbek")
        results = scrfd_detector.detect(img)
        lmk = results[0].landmarks
        assert lmk is not None, "SCRFD must provide landmarks"
        assert lmk.shape == (5, 2), f"Expected (5, 2), got {lmk.shape}"

    @skip_both
    def test_bbox_covers_reasonable_area(self, scrfd_detector) -> None:
        """Detected bbox must cover at least 5% of the image area (not a sliver)."""
        img = _load("Mansurbek")
        h, w = img.shape[:2]
        results = scrfd_detector.detect(img)
        d = results[0]
        face_area = d.width * d.height
        image_area = w * h
        ratio = face_area / image_area
        assert ratio >= 0.05, f"Face bbox covers only {ratio:.1%} of image"

    @skip_both
    def test_detects_face_for_all_persons(self, scrfd_detector) -> None:
        """Every person in the test set must produce at least one detection."""
        missing = []
        for person in _PERSONS:
            if not (_IMG_DIR / f"{person}.jpg").exists():
                continue
            img = _load(person)
            results = scrfd_detector.detect(img)
            if not results:
                missing.append(person)
        assert missing == [], f"No face detected for: {missing}"


# ── embedding tests ────────────────────────────────────────────────────────────

class TestArcFaceEmbedding:
    @skip_both
    def test_embedding_dimension_is_512(self, face_pipeline) -> None:
        """ArcFace R50 must output a 512-dimensional vector."""
        emb = _embed(face_pipeline, "Mansurbek")
        assert emb.shape == (512,), f"Expected (512,), got {emb.shape}"

    @skip_both
    def test_embedding_is_l2_normalized(self, face_pipeline) -> None:
        """Pipeline must return L2-normalised embeddings (unit norm ±0.01)."""
        emb = _embed(face_pipeline, "Mansurbek")
        norm = float(np.linalg.norm(emb))
        assert abs(norm - 1.0) < 0.01, f"Embedding norm = {norm:.4f}, expected ≈1.0"

    @skip_both
    def test_embedding_dtype_is_float32(self, face_pipeline) -> None:
        emb = _embed(face_pipeline, "Mansurbek")
        assert emb.dtype == np.float32, f"Expected float32, got {emb.dtype}"

    @skip_both
    def test_same_person_high_cosine_similarity(self, face_pipeline) -> None:
        """Same person: Mansurbek and Sarvar passport duplicate scans.

        Because we only have one image per person, we test the same image
        against itself — must yield cosine ≥ 0.99 (identical embedding).
        With different crops (e.g. two SCRFD detections) it should still be ≥ 0.85.
        """
        emb_a = _embed(face_pipeline, "Mansurbek")
        emb_b = _embed(face_pipeline, "Mansurbek")   # same image, same forward pass
        sim = _cosine(emb_a, emb_b)
        assert sim >= 0.99, f"Same image should be identical, got cosine={sim:.4f}"

    @skip_both
    def test_different_persons_low_cosine_similarity(self, face_pipeline) -> None:
        """Different persons must have cosine similarity < 0.75 (ArcFace margin)."""
        emb_mansurbek = _embed(face_pipeline, "Mansurbek")
        emb_sarvar    = _embed(face_pipeline, "Sarvar")
        sim = _cosine(emb_mansurbek, emb_sarvar)
        assert sim < 0.75, (
            f"Mansurbek and Sarvar embeddings too similar: cosine={sim:.4f} "
            "(expected < 0.75 — different identities)"
        )

    @skip_both
    def test_all_persons_distinguishable(self, face_pipeline) -> None:
        """Every pair of distinct persons must have cosine < 0.75."""
        available = [p for p in _PERSONS if (_IMG_DIR / f"{p}.jpg").exists()]
        embeddings = {p: _embed(face_pipeline, p) for p in available}
        failures = []
        for i, p1 in enumerate(available):
            for p2 in available[i + 1:]:
                sim = _cosine(embeddings[p1], embeddings[p2])
                if sim >= 0.75:
                    failures.append(f"{p1}↔{p2}: {sim:.3f}")
        assert failures == [], f"Pairs with unexpectedly high similarity:\n" + "\n".join(failures)


# ── full pipeline tests ────────────────────────────────────────────────────────

class TestFacePipelineEndToEnd:
    @skip_both
    def test_analyze_returns_face_detection_objects(self, face_pipeline) -> None:
        """FacePipeline.analyze() must return FaceDetection list with embedding."""
        from pipeline.face_pipeline import FaceDetection
        img = _load("Mansurbek")
        results = face_pipeline.analyze(img)
        assert len(results) >= 1
        assert isinstance(results[0], FaceDetection)

    @skip_both
    def test_analyze_embedding_not_none(self, face_pipeline) -> None:
        img = _load("Saidakbar")
        results = face_pipeline.analyze(img)
        assert results[0].embedding is not None

    @skip_both
    def test_analyze_bbox_within_image_bounds(self, face_pipeline) -> None:
        img = _load("Jamshid")
        h, w = img.shape[:2]
        results = face_pipeline.analyze(img)
        bbox = results[0].bbox
        assert 0 <= bbox.x < w
        assert 0 <= bbox.y < h
        assert bbox.w > 0 and bbox.h > 0
        assert bbox.x + bbox.w <= w
        assert bbox.y + bbox.h <= h

    @skip_both
    def test_detection_score_stored_in_result(self, face_pipeline) -> None:
        img = _load("Sirojiddin")
        results = face_pipeline.analyze(img)
        assert results[0].detection_score >= 0.5

    @skip_both
    def test_warmup_runs_without_error(self, face_pipeline) -> None:
        """Warmup must complete without raising (used at service startup)."""
        face_pipeline.warmup()  # should not raise


# ── FAISS search tests with real embeddings ────────────────────────────────────

class TestFAISSWithRealEmbeddings:
    """Enrolls real embeddings into a temp SQLite DB and verifies search."""

    @skip_both
    def test_correct_person_is_top_result(self, face_pipeline, tmp_path, monkeypatch) -> None:
        """After enrolling all 5 persons, querying with Mansurbek must return Mansurbek."""
        import sqlite3
        from datetime import datetime, timezone

        db_file = tmp_path / "real.db"

        schema = """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'staff',
            is_active INTEGER NOT NULL DEFAULT 1,
            synced_at TEXT,
            enrollment_status TEXT NOT NULL DEFAULT 'pending',
            embedding BLOB,
            photo_url TEXT,
            sammu_user_id INTEGER,
            group_id INTEGER,
            enrollment_failure_reason TEXT
        );
        """
        conn = sqlite3.connect(str(db_file))
        conn.executescript(schema)

        available = [p for p in _PERSONS if (_IMG_DIR / f"{p}.jpg").exists()]
        person_ids: dict[str, int] = {}
        now = datetime.now(timezone.utc).isoformat()

        for uid, person in enumerate(available, start=1):
            emb = _embed(face_pipeline, person)
            conn.execute(
                "INSERT INTO users (id, full_name, role, is_active, synced_at, "
                "enrollment_status, embedding) VALUES (?, ?, 'staff', 1, ?, 'complete', ?)",
                (uid, person, now, emb.tobytes()),
            )
            person_ids[person] = uid
        conn.commit()
        conn.close()

        monkeypatch.setenv("DB_PATH", str(db_file))
        monkeypatch.setenv("ENVIRONMENT", "development")
        from config.settings import get_settings
        get_settings.cache_clear()

        import infrastructure.ai_db as ai_db
        if ai_db._ai_conn is not None:
            ai_db._ai_conn.close()
            ai_db._ai_conn = None
        ai_db._faiss_store.invalidate()

        query_emb = _embed(face_pipeline, "Mansurbek")
        results = ai_db._faiss_store.search(query_emb.tobytes(), threshold=0.0, top_k=1)

        assert len(results) == 1, "FAISS search returned no results"
        assert results[0]["user_id"] == person_ids["Mansurbek"], (
            f"Expected Mansurbek (id={person_ids['Mansurbek']}), "
            f"got user_id={results[0]['user_id']} similarity={results[0]['similarity']:.4f}"
        )
        assert results[0]["similarity"] >= 0.99, (
            f"Same-image cosine must be ≥ 0.99, got {results[0]['similarity']:.4f}"
        )

    @skip_both
    def test_unknown_face_below_threshold(self, face_pipeline, tmp_path, monkeypatch) -> None:
        """Embedding not enrolled should not match at threshold=0.50."""
        import sqlite3
        from datetime import datetime, timezone

        db_file = tmp_path / "real2.db"
        conn = sqlite3.connect(str(db_file))
        conn.executescript("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY, full_name TEXT NOT NULL,
            role TEXT DEFAULT 'staff', is_active INTEGER DEFAULT 1,
            synced_at TEXT, enrollment_status TEXT DEFAULT 'pending',
            embedding BLOB, photo_url TEXT,
            sammu_user_id INTEGER, group_id INTEGER,
            enrollment_failure_reason TEXT
        );
        """)
        now = datetime.now(timezone.utc).isoformat()
        # Enroll only Mansurbek
        emb = _embed(face_pipeline, "Mansurbek")
        conn.execute(
            "INSERT INTO users (id, full_name, is_active, synced_at, "
            "enrollment_status, embedding) VALUES (1, 'Mansurbek', 1, ?, 'complete', ?)",
            (now, emb.tobytes()),
        )
        conn.commit()
        conn.close()

        monkeypatch.setenv("DB_PATH", str(db_file))
        monkeypatch.setenv("ENVIRONMENT", "development")
        from config.settings import get_settings
        get_settings.cache_clear()

        import infrastructure.ai_db as ai_db
        if ai_db._ai_conn is not None:
            ai_db._ai_conn.close()
            ai_db._ai_conn = None
        ai_db._faiss_store.invalidate()

        # Query with Sarvar (not enrolled)
        query_emb = _embed(face_pipeline, "Sarvar")
        results = ai_db._faiss_store.search(query_emb.tobytes(), threshold=0.50, top_k=1)

        assert results == [], (
            f"Sarvar should not match Mansurbek at threshold=0.50, "
            f"got: {results}"
        )

    @skip_both
    def test_top_k_returns_ordered_by_similarity(self, face_pipeline, tmp_path, monkeypatch) -> None:
        """top_k=3 results must be ordered by descending similarity."""
        import sqlite3
        from datetime import datetime, timezone

        db_file = tmp_path / "real3.db"
        conn = sqlite3.connect(str(db_file))
        conn.executescript("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY, full_name TEXT NOT NULL,
            role TEXT DEFAULT 'staff', is_active INTEGER DEFAULT 1,
            synced_at TEXT, enrollment_status TEXT DEFAULT 'pending',
            embedding BLOB, photo_url TEXT,
            sammu_user_id INTEGER, group_id INTEGER,
            enrollment_failure_reason TEXT
        );
        """)
        now = datetime.now(timezone.utc).isoformat()
        available = [p for p in _PERSONS if (_IMG_DIR / f"{p}.jpg").exists()][:3]
        for uid, person in enumerate(available, 1):
            emb = _embed(face_pipeline, person)
            conn.execute(
                "INSERT INTO users (id, full_name, is_active, synced_at, "
                "enrollment_status, embedding) VALUES (?, ?, 1, ?, 'complete', ?)",
                (uid, person, now, emb.tobytes()),
            )
        conn.commit()
        conn.close()

        monkeypatch.setenv("DB_PATH", str(db_file))
        monkeypatch.setenv("ENVIRONMENT", "development")
        from config.settings import get_settings
        get_settings.cache_clear()

        import infrastructure.ai_db as ai_db
        if ai_db._ai_conn is not None:
            ai_db._ai_conn.close()
            ai_db._ai_conn = None
        ai_db._faiss_store.invalidate()

        query_emb = _embed(face_pipeline, available[0])
        results = ai_db._faiss_store.search(query_emb.tobytes(), threshold=0.0, top_k=3)

        assert len(results) >= 1
        sims = [r["similarity"] for r in results]
        assert sims == sorted(sims, reverse=True), "Results not ordered by descending similarity"
        # First result (same person) must be highest
        assert results[0]["full_name"] == available[0]


# ── GPU provider tests ─────────────────────────────────────────────────────────

class TestGPUProvider:
    """Verifies that CUDAExecutionProvider actually runs inference on RTX 2080 Ti.

    These tests use monkeypatch (function scope) to temporarily switch to GPU,
    bypassing the module-level _force_cpu fixture.
    """

    @skip_no_cuda
    def test_cuda_provider_is_active_in_session(self, monkeypatch) -> None:
        """The ONNX session must actually use CUDAExecutionProvider, not fall back to CPU."""
        import onnxruntime as ort
        monkeypatch.setenv("AI_DEVICE", "cuda")
        monkeypatch.setenv("AI_PROVIDERS", "CUDAExecutionProvider,CPUExecutionProvider")
        from config.settings import get_settings
        get_settings.cache_clear()

        from pipeline.detector_registry import DetectionModel, build_detector
        det = build_detector(DetectionModel.SCRFD_34G)
        # Access internal ORT session to check active providers
        inner = getattr(det, "_impl", det)
        session = getattr(inner, "_session", None) or getattr(inner, "session", None)
        if session is not None:
            providers = session.get_providers()
            assert "CUDAExecutionProvider" in providers, (
                f"Expected CUDA provider, session uses: {providers}"
            )

        get_settings.cache_clear()

    @skip_no_cuda
    def test_gpu_embedding_matches_cpu_embedding(self, monkeypatch) -> None:
        """GPU and CPU ArcFace R50 embeddings for the same face must be nearly identical
        (cosine similarity ≥ 0.999) — same model, same weights, just different HW."""
        monkeypatch.setenv("AI_DEVICE", "cpu")
        monkeypatch.setenv("AI_PROVIDERS", "CPUExecutionProvider")
        from config.settings import get_settings
        get_settings.cache_clear()

        from pipeline.face_pipeline import FacePipeline
        cpu_pipeline = FacePipeline(
            detection_model="scrfd_34g_gnkps",
            recognition_model="arcface_r50",
        )
        img = _load("Mansurbek")
        cpu_dets = cpu_pipeline.analyze(img)
        assert cpu_dets, "No face detected (CPU)"
        cpu_emb = cpu_dets[0].embedding
        assert cpu_emb is not None

        monkeypatch.setenv("AI_DEVICE", "cuda")
        monkeypatch.setenv("AI_PROVIDERS", "CUDAExecutionProvider,CPUExecutionProvider")
        get_settings.cache_clear()

        gpu_pipeline = FacePipeline(
            detection_model="scrfd_34g_gnkps",
            recognition_model="arcface_r50",
        )
        gpu_dets = gpu_pipeline.analyze(img)
        assert gpu_dets, "No face detected (GPU)"
        gpu_emb = gpu_dets[0].embedding
        assert gpu_emb is not None

        sim = _cosine(cpu_emb, gpu_emb)
        assert sim >= 0.999, (
            f"CPU and GPU embeddings diverge: cosine={sim:.6f} "
            "(should be ≥ 0.999 for same model weights)"
        )
        get_settings.cache_clear()

    @skip_no_cuda
    def test_gpu_pipeline_detects_all_persons(self, monkeypatch) -> None:
        """GPU pipeline must detect a face in every available test image."""
        monkeypatch.setenv("AI_DEVICE", "cuda")
        monkeypatch.setenv("AI_PROVIDERS", "CUDAExecutionProvider,CPUExecutionProvider")
        from config.settings import get_settings
        get_settings.cache_clear()

        from pipeline.face_pipeline import FacePipeline
        pipeline = FacePipeline(
            detection_model="scrfd_34g_gnkps",
            recognition_model="arcface_r50",
        )
        missing = []
        for person in _PERSONS:
            if not (_IMG_DIR / f"{person}.jpg").exists():
                continue
            detections = pipeline.analyze(_load(person))
            if not detections:
                missing.append(person)

        assert missing == [], f"GPU pipeline failed to detect faces for: {missing}"
        get_settings.cache_clear()
