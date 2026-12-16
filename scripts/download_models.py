#!/usr/bin/env python3
"""
Offline deployment model downloader.

Run ONCE on a machine with internet access, then copy the populated
models/ directory to the production server — no internet needed at runtime.

Usage:
    python scripts/download_models.py [--bundle buffalo_l|buffalo_s|antelopev2]

Populates:
    models/detection/yolov11n-face.onnx   (~10 MB)
    models/detection/scrfd_34g_gnkps.onnx (~39 MB, optional)
    models/insightface/buffalo_l/         (~170 MB, default)
    models/insightface/buffalo_s/         (~25 MB, optional)
    models/insightface/antelopev2/        (~260 MB, optional)
"""

from __future__ import annotations

import argparse
import shutil
import sys
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DETECTION_DIR = PROJECT_ROOT / "models" / "detection"
INSIGHTFACE_DIR = PROJECT_ROOT / "models" / "insightface"

DETECTION_MODELS = {
    # yolov11n-face.onnx — lokal keshdan olinadi (~/.cache/sas_models/)
    # Agar yo'q bo'lsa: ultralytics eksporti yoki loyiha administratoridan oling.
    "yolov11n-face": None,
    "scrfd_34g_gnkps": (
        "https://huggingface.co/immich-app/scrfd_34g_gnkps/resolve/main/detection/model.onnx"
    ),
}

# Lokal kesh joylari (Internetdan yuklab olmay)
DETECTION_LOCAL_CACHES = [
    Path.home() / ".cache" / "sas_models",
    Path.home() / ".cache" / "huggingface" / "hub",
]

INSIGHTFACE_BUNDLES = ["buffalo_l", "buffalo_s", "antelopev2"]


def _progress(count: int, block: int, total: int) -> None:
    pct = min(count * block * 100 // total, 100) if total > 0 else 0
    print(f"\r  {pct:3d}%", end="", flush=True)


def download_detection(name: str) -> None:
    dest = DETECTION_DIR / f"{name}.onnx"
    if dest.exists():
        print(f"  already exists: {dest.relative_to(PROJECT_ROOT)}")
        return

    DETECTION_DIR.mkdir(parents=True, exist_ok=True)

    # Avval lokal keshni tekshir — internet kerak emas
    for cache_dir in DETECTION_LOCAL_CACHES:
        cached = cache_dir / f"{name}.onnx"
        if cached.exists():
            shutil.copy2(cached, dest)
            print(f"  copied from local cache → {dest.relative_to(PROJECT_ROOT)}")
            return

    url = DETECTION_MODELS[name]
    if url is None:
        print(
            f"  ERROR: {name}.onnx not found in local cache and no public URL available.",
            file=sys.stderr,
        )
        print(f"  Lokal kesh joylari: {[str(c) for c in DETECTION_LOCAL_CACHES]}", file=sys.stderr)
        print("  Loyiha administratoridan yolov11n-face.onnx faylini oling.", file=sys.stderr)
        return

    print(f"  downloading {name}.onnx ...")
    urllib.request.urlretrieve(url, dest, reporthook=_progress)
    print(
        f"\r  saved → {dest.relative_to(PROJECT_ROOT)} ({dest.stat().st_size // 1024 // 1024} MB)"
    )


def download_insightface_bundle(bundle: str) -> None:
    dest = INSIGHTFACE_DIR / bundle
    if dest.exists() and any(dest.glob("*.onnx")):
        print(f"  already exists: {dest.relative_to(PROJECT_ROOT)}/")
        return

    INSIGHTFACE_DIR.mkdir(parents=True, exist_ok=True)

    # Check default InsightFace cache (~/.insightface/models/<bundle>) first —
    # avoids re-downloading when models are already on this machine.
    local_cache = Path.home() / ".insightface" / "models" / bundle
    if local_cache.exists() and any(local_cache.glob("*.onnx")):
        print(f"  copying from local cache {local_cache} ...")
        shutil.copytree(local_cache, dest)
    else:
        # Download via InsightFace into a temp root, then copy to our directory.
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            print(f"  downloading {bundle} via InsightFace ...")
            try:
                from insightface.app import FaceAnalysis

                fa = FaceAnalysis(name=bundle, root=str(tmp_root))
                fa.prepare(ctx_id=-1)
            except Exception as exc:
                print(f"\n  ERROR: {exc}", file=sys.stderr)
                sys.exit(1)

            src = tmp_root / "models" / bundle
            if not src.exists():
                print(f"\n  ERROR: expected {src} after download", file=sys.stderr)
                sys.exit(1)

            shutil.copytree(src, dest)

    total_mb = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) // 1024 // 1024
    print(f"  saved → {dest.relative_to(PROJECT_ROOT)}/ ({total_mb} MB)")


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--bundle",
        choices=INSIGHTFACE_BUNDLES,
        default=None,
        help="Extra InsightFace bundle to download (buffalo_l always included)",
    )
    ap.add_argument(
        "--detection",
        choices=list(DETECTION_MODELS),
        nargs="*",
        default=["yolov11n-face"],
        help="Detection models to download (default: yolov11n-face)",
    )
    ap.add_argument("--all", action="store_true", help="Download everything")
    args = ap.parse_args()

    det_models = list(DETECTION_MODELS) if args.all else (args.detection or ["yolov11n-face"])
    bundles = (
        INSIGHTFACE_BUNDLES if args.all else list({b for b in ["buffalo_l", args.bundle] if b})
    )

    print(f"Target directory: {PROJECT_ROOT}/models/\n")

    print("=== Detection models ===")
    for name in det_models:
        download_detection(name)

    print("\n=== InsightFace bundles ===")
    for bundle in bundles:
        download_insightface_bundle(bundle)

    print("\nDone. Copy the models/ directory to the production server:")
    print(f"  rsync -av {PROJECT_ROOT}/models/ user@server:/opt/attendance/models/")


if __name__ == "__main__":
    main()
