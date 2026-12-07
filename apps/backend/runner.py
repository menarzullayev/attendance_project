"""Headless runner — kameradan kelgan kadrlar AI orqali sammu.uz'ga yo'naltiriladi.

No HTTP server. No FastAPI. No frontend. Just:

    RTSP camera → ByteTrack → ArcFace → recognition_events → sammu.uz visit-api

Run:
    python -m apps.backend.runner    # dev (via venv)
    attendance-server                 # production binary (PyInstaller)
"""

from __future__ import annotations

import asyncio
import queue as _queue
import signal
import threading

from loguru import logger

from config.settings import get_settings
from infrastructure.logging import setup_logging
from workers.ai_worker import ai_worker_loop
from workers.alert_worker import alert_worker_loop
from workers.camera import camera_loop
from workers.enrollment_worker import enrollment_worker_loop
from workers.sync_worker import sync_worker_loop


async def _run() -> int:
    settings = get_settings()
    setup_logging()
    settings.STORAGE_LOCAL_PATH.mkdir(parents=True, exist_ok=True)

    # Suppress ONNX Runtime provider/Memcpy chatter (the face_pipeline emits
    # the real device line for operator visibility).
    try:
        import onnxruntime as ort

        ort.set_default_logger_severity(3)  # 3=ERROR, 4=FATAL
    except ImportError:  # pragma: no cover
        pass  # pragma: no cover

    logger.bind(
        app=settings.APP_NAME,
        env=settings.ENVIRONMENT,
        instance=settings.INSTANCE_NAME,
        camera_id=settings.CAMERA_ID,
    ).info("attendance worker starting")

    from infrastructure.migrate import run_migrations

    run_migrations()

    # Cross-thread signalling between camera (asyncio) and AI worker (thread).
    shutdown = asyncio.Event()
    frame_queue: _queue.Queue = _queue.Queue(maxsize=2)
    loop = asyncio.get_running_loop()

    # Graceful shutdown on SIGTERM (systemd) / SIGINT (Ctrl-C).
    def _signal_handler(signame: str) -> None:
        logger.info("signal received, shutting down", signal=signame)
        shutdown.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, _signal_handler, sig.name)

    # AI worker — dedicated thread to avoid asyncio scheduling overhead.
    ai_thread = threading.Thread(
        target=ai_worker_loop,
        args=(frame_queue, shutdown, loop),
        daemon=True,
        name="ai-worker",
    )
    ai_thread.start()

    tasks: list[asyncio.Task] = []

    # Camera 1 — kirish (entrance)
    tasks.append(
        asyncio.create_task(
            camera_loop(
                camera_id=settings.CAMERA_ID,
                source=settings.CAMERA_SOURCE,
                frame_queue=frame_queue,
                target_fps=settings.TARGET_FPS,
                shutdown=shutdown,
            ),
            name="camera-1",
        )
    )

    # Camera 2 — chiqish (exit), optional
    if settings.CAMERA_2_ENABLED and settings.CAMERA_2_SOURCE:
        tasks.append(
            asyncio.create_task(
                camera_loop(
                    camera_id=settings.CAMERA_2_ID,
                    source=settings.CAMERA_2_SOURCE,
                    frame_queue=frame_queue,
                    target_fps=settings.TARGET_FPS,
                    shutdown=shutdown,
                ),
                name="camera-2",
            )
        )

    # Enrollment worker: pull users + generate embeddings from sammu.uz Yii2.
    tasks.append(asyncio.create_task(enrollment_worker_loop(shutdown), name="enrollment-worker"))

    # Sync worker: retry visits whose immediate push to sammu.uz failed.
    tasks.append(asyncio.create_task(sync_worker_loop(shutdown), name="sync-worker"))

    # Alert worker: Telegram messages to the admins (no-op without a token).
    tasks.append(asyncio.create_task(alert_worker_loop(shutdown), name="alert-worker"))

    logger.info("workers started", count=len(tasks))

    # Park until SIGTERM/SIGINT. shutdown.set() makes wait() return.
    await shutdown.wait()

    # ─── Shutdown ───
    logger.info("shutting down workers")
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    ai_thread.join(timeout=5.0)
    logger.info("shutdown complete")
    return 0


def main() -> int:
    try:
        return asyncio.run(_run())
    except KeyboardInterrupt:  # pragma: no cover
        return 130  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
