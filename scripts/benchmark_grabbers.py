"""Compare frame-grabber backends on the live RTSP camera.

Three configurations are tested back-to-back:
  - cv2.VideoCapture + FFmpeg  (current default RTSPGrabber)
  - GStreamer + avdec_h264     (CPU decode)
  - GStreamer + nvh264dec      (NVIDIA NVDEC hardware decode)

For each we measure:
  - Throughput (frames per second pulled from the grabber)
  - Wall-clock latency (time from first request to first frame)
  - CPU utilisation of the python process during the test window
  - Peak GPU utilisation reported by nvidia-smi

Usage:
  export CAMERA_SOURCE="rtsp://admin:PASSWORD@10.100.143.91:554/live/device0/channel0/stream0"
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/benchmark_grabbers.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "backend"))

from gst_grabber import build_gstreamer_from_url  # noqa: E402
from pipeline import build_grabber  # noqa: E402


N_FRAMES = 100


def _sample_gpu_utilisation(stop_event: threading.Event, samples: list[int]) -> None:
    while not stop_event.is_set():
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                stderr=subprocess.DEVNULL,
                text=True,
            ).strip()
            samples.append(int(out.splitlines()[0]))
        except Exception:
            pass
        time.sleep(0.2)


def _sample_cpu_utilisation(stop_event: threading.Event, samples: list[float]) -> None:
    try:
        import psutil  # type: ignore[import-untyped]
    except ImportError:
        return
    proc = psutil.Process()
    proc.cpu_percent(None)
    while not stop_event.is_set():
        samples.append(proc.cpu_percent(interval=0.2))


def run(
    label: str,
    *,
    mode: str,
    source: str,
    backend: str = "cv2",
    use_nvdec: bool = False,
) -> dict[str, float]:
    print(f"\n── {label} ──")
    stop = threading.Event()
    gpu_samples: list[int] = []
    cpu_samples: list[float] = []
    gpu_thread = threading.Thread(
        target=_sample_gpu_utilisation, args=(stop, gpu_samples), daemon=True
    )
    cpu_thread = threading.Thread(
        target=_sample_cpu_utilisation, args=(stop, cpu_samples), daemon=True
    )

    t_init = time.monotonic()
    if backend == "gstreamer":
        grabber = build_gstreamer_from_url(source, use_nvdec=use_nvdec)
    else:
        grabber = build_grabber(mode, source)
    init_latency = time.monotonic() - t_init

    gpu_thread.start()
    cpu_thread.start()

    t_first: float | None = None
    t0 = time.monotonic()
    for i, frame in enumerate(grabber):
        if t_first is None:
            t_first = time.monotonic()
            first_frame_latency = t_first - t0
            print(f"    first frame in {first_frame_latency * 1000:.0f} ms "
                  f"(shape={frame.shape})")
        if i + 1 >= N_FRAMES:
            break

    dt = time.monotonic() - t0
    stop.set()
    gpu_thread.join(timeout=1)
    cpu_thread.join(timeout=1)

    fps = N_FRAMES / dt
    cpu_avg = (sum(cpu_samples) / len(cpu_samples)) if cpu_samples else 0.0
    gpu_avg = (sum(gpu_samples) / len(gpu_samples)) if gpu_samples else 0.0
    gpu_peak = max(gpu_samples) if gpu_samples else 0

    grabber.release()

    print(f"    {N_FRAMES} frames in {dt:.2f}s  →  {fps:.1f} fps")
    print(f"    init={init_latency * 1000:.0f}ms, first_frame={(t_first - t0) * 1000:.0f}ms")
    print(f"    CPU avg = {cpu_avg:5.1f}%   GPU avg = {gpu_avg:5.1f}%   GPU peak = {gpu_peak}%")

    return {
        "fps": fps,
        "init_ms": init_latency * 1000,
        "first_frame_ms": (t_first - t0) * 1000 if t_first else float("nan"),
        "cpu_avg": cpu_avg,
        "gpu_avg": gpu_avg,
        "gpu_peak": float(gpu_peak),
    }


def main() -> int:
    rtsp_url = os.environ.get("CAMERA_SOURCE")
    if not rtsp_url:
        sys.exit("Set CAMERA_SOURCE to the RTSP URL (with embedded credentials).")

    results: dict[str, dict[str, float]] = {}

    results["cv2+FFmpeg"] = run(
        "cv2.VideoCapture + FFmpeg", mode="rtsp", source=rtsp_url
    )
    results["GStreamer+CPU"] = run(
        "GStreamer + avdec_h264", mode="rtsp", source=rtsp_url, backend="gstreamer"
    )
    results["GStreamer+NVDEC"] = run(
        "GStreamer + nvh264dec (NVDEC)",
        mode="rtsp", source=rtsp_url, backend="gstreamer", use_nvdec=True,
    )

    print("\n" + "═" * 70)
    print("  SUMMARY")
    print("═" * 70)
    print(f"{'Backend':<22} {'fps':>7} {'first_ms':>10} {'CPU%':>7} {'GPU%':>7}")
    print("─" * 70)
    for name, r in results.items():
        print(f"{name:<22} {r['fps']:>7.1f} {r['first_frame_ms']:>10.0f} "
              f"{r['cpu_avg']:>7.1f} {r['gpu_avg']:>7.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
