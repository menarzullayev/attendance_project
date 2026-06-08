"""CPU vs GPU inference benchmark — SCRFD-34G + ArcFace R50.

Usage:
    python scripts/benchmark_gpu_vs_cpu.py

Measures per-stage and full-pipeline latency on RTX 2080 Ti vs CPU.
Output: table with speedup ratios.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from loguru import logger

# ── env defaults ──────────────────────────────────────────────────────────────
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("DB_PATH", "/tmp/bench_dummy.db")

# ── constants ─────────────────────────────────────────────────────────────────
IMG_DIR = Path("/srv/nfs/data/passport/jpg")
PERSONS = ["Mansurbek", "Jamshid", "Saidakbar", "Sirojiddin", "Sarvar"]
N_WARMUP = 5
N_ITERS = 30


def _out(line: str = "") -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _load_images() -> list[np.ndarray]:
    imgs = []
    for p in PERSONS:
        path = IMG_DIR / f"{p}.jpg"
        img = cv2.imread(str(path))
        if img is not None:
            imgs.append(img)
    if not imgs:
        logger.error("No images found at {}", IMG_DIR)
        sys.exit(1)
    return imgs


def _mean_ms(fn, args_list: list, *, n: int, warmup: int) -> float:
    """Mean latency in ms over n × len(args_list) runs after warmup × len(args_list) warm runs."""
    for a in args_list:
        for _ in range(warmup):
            fn(a)
    t0 = time.perf_counter()
    for _ in range(n):
        for a in args_list:
            fn(a)
    total_runs = n * len(args_list)
    return (time.perf_counter() - t0) / total_runs * 1000


def _setup_env(device: str, providers: list[str]) -> None:
    os.environ["AI_DEVICE"] = device
    os.environ["AI_PROVIDERS"] = ",".join(providers)
    from config.settings import get_settings
    get_settings.cache_clear()


def _bench_detection(imgs: list[np.ndarray], device: str, providers: list[str]) -> float:
    _setup_env(device, providers)
    from pipeline.detector_registry import DetectionModel, build_detector
    det = build_detector(DetectionModel.SCRFD_34G)
    det.warmup()
    return _mean_ms(det.detect, imgs, n=N_ITERS, warmup=N_WARMUP)


def _bench_recognition(imgs: list[np.ndarray], device: str, providers: list[str]) -> float:
    """Align first face → measure ArcFace embedding speed."""
    _setup_env(device, providers)
    from pipeline.detector_registry import DetectionModel, build_detector
    from pipeline.recognition_registry import RecognitionModel, align_face, build_recognizer

    det = build_detector(DetectionModel.SCRFD_34G)
    rec = build_recognizer(RecognitionModel.ARCFACE_R50)
    rec.warmup()

    aligned: list[np.ndarray] = []
    for img in imgs:
        faces = det.detect(img)
        if faces and faces[0].landmarks is not None:
            aligned.append(align_face(img, np.asarray(faces[0].landmarks, dtype=np.float32)))

    if not aligned:
        return 0.0
    return _mean_ms(rec.get_embedding, aligned, n=N_ITERS, warmup=N_WARMUP)


def _bench_full_pipeline(imgs: list[np.ndarray], device: str, providers: list[str]) -> float:
    _setup_env(device, providers)
    from pipeline.face_pipeline import FacePipeline
    p = FacePipeline(detection_model="scrfd_34g_gnkps", recognition_model="arcface_r50")
    p.warmup()
    return _mean_ms(p.analyze, imgs, n=N_ITERS, warmup=N_WARMUP)


def _row(label: str, cpu_ms: float, gpu_ms: float) -> str:
    speedup = cpu_ms / gpu_ms if gpu_ms > 0 else float("inf")
    return f"  {label:<36} {cpu_ms:>8.2f} ms  {gpu_ms:>8.2f} ms  {speedup:>7.2f}x"


def main() -> None:
    import onnxruntime as ort

    avail = ort.get_available_providers()
    _out()
    _out("=== ONNX Runtime ===")
    _out(f"  Version   : {ort.__version__}")
    _out(f"  Providers : {', '.join(avail)}")

    if "CUDAExecutionProvider" not in avail:
        logger.error("CUDAExecutionProvider not available — cannot benchmark GPU")
        sys.exit(1)

    imgs = _load_images()
    _out(
        f"\n  Images: {len(imgs)} persons  |  "
        f"Warmup: {N_WARMUP}/img  |  Iters: {N_ITERS}/img × {len(imgs)} = {N_ITERS*len(imgs)} runs\n"
    )

    CPU = ["CPUExecutionProvider"]
    GPU = ["CUDAExecutionProvider", "CPUExecutionProvider"]

    logger.info("Stage 1/3 — SCRFD-34G detection (CPU)…")
    det_cpu = _bench_detection(imgs, "cpu", CPU)
    logger.info("Stage 1/3 — SCRFD-34G detection (GPU)…")
    det_gpu = _bench_detection(imgs, "cuda", GPU)

    logger.info("Stage 2/3 — ArcFace R50 recognition (CPU)…")
    rec_cpu = _bench_recognition(imgs, "cpu", CPU)
    logger.info("Stage 2/3 — ArcFace R50 recognition (GPU)…")
    rec_gpu = _bench_recognition(imgs, "cuda", GPU)

    logger.info("Stage 3/3 — Full pipeline (CPU)…")
    full_cpu = _bench_full_pipeline(imgs, "cpu", CPU)
    logger.info("Stage 3/3 — Full pipeline (GPU)…")
    full_gpu = _bench_full_pipeline(imgs, "cuda", GPU)

    sep  = "=" * 74
    dash = "-" * 74
    hdr  = f"  {'Stage':<36} {'CPU':>10}   {'GPU':>10}  {'Speedup':>9}"
    _out()
    _out(sep)
    _out(hdr)
    _out(dash)
    _out(_row("SCRFD-34G detection",           det_cpu,  det_gpu))
    _out(_row("ArcFace R50 recognition",       rec_cpu,  rec_gpu))
    _out(_row("Full pipeline (det+align+rec)", full_cpu, full_gpu))
    _out(sep)

    fps_cpu   = 1000 / full_cpu
    fps_gpu   = 1000 / full_gpu
    speedup   = full_cpu / full_gpu
    _out()
    _out("  Throughput (full pipeline):")
    _out(f"    CPU : {fps_cpu:6.1f} FPS")
    _out(f"    GPU : {fps_gpu:6.1f} FPS  ({speedup:.1f}x faster)")
    _out()

    out = Path("benchmark_results.txt")
    out.write_text(
        f"SCRFD-34G detection  : CPU {det_cpu:.2f} ms | GPU {det_gpu:.2f} ms | {det_cpu/det_gpu:.2f}x\n"
        f"ArcFace R50 recog    : CPU {rec_cpu:.2f} ms | GPU {rec_gpu:.2f} ms | {rec_cpu/rec_gpu:.2f}x\n"
        f"Full pipeline        : CPU {full_cpu:.2f} ms | GPU {full_gpu:.2f} ms | {full_cpu/full_gpu:.2f}x\n"
        f"FPS                  : CPU {fps_cpu:.1f} | GPU {fps_gpu:.1f}\n"
    )
    _out(f"  Results saved → {out.resolve()}")
    _out()


if __name__ == "__main__":
    main()
