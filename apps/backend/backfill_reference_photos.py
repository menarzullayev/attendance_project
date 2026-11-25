"""Cache enrolment photos for users who were enrolled before caching existed.

The enrolment worker now stores a downscaled copy of each photo it uses, but
the 1908 users already marked 'complete' are skipped by the batch and would
never get one — leaving the accuracy dashboard with nothing to compare captures
against. This backfills them once.

    ATTENDANCE_HOME=... ATTENDANCE_ENV_FILE=in.env .venv/bin/python backfill_reference_photos.py
"""

from __future__ import annotations

import asyncio
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config.settings import get_settings  # noqa: E402
from infrastructure.yii2 import Yii2HttpClient  # noqa: E402
from workers.enrollment_worker import (  # noqa: E402
    _decode_photo,
    cache_reference_photo,
    reference_photo_dir,
)

CONCURRENCY = 6


async def worker(
    name: int,
    queue: asyncio.Queue,
    client: Yii2HttpClient,
    stats: dict[str, int],
) -> None:
    while True:
        item = await queue.get()
        if item is None:
            queue.task_done()
            return
        user_id, photo_url = item
        try:
            data = await client.download_photo(photo_url)
            img = _decode_photo(data)
            if img is None:
                stats["decode_failed"] += 1
            elif cache_reference_photo(user_id, img):
                stats["cached"] += 1
            else:
                stats["write_failed"] += 1
        except Exception:
            stats["download_failed"] += 1
        finally:
            queue.task_done()
            done = sum(stats.values())
            if done % 100 == 0:
                print(f"  {done} processed — {stats}", flush=True)


async def main() -> int:
    settings = get_settings()
    out_dir = reference_photo_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(f"file:{settings.DB_PATH}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT id, photo_url FROM users"
        " WHERE embedding IS NOT NULL AND photo_url IS NOT NULL AND photo_url <> ''"
    ).fetchall()
    conn.close()

    todo = [(uid, url) for uid, url in rows if not (out_dir / f"{uid}.jpg").is_file()]
    print(f"users with embeddings: {len(rows)}  |  missing a cached photo: {len(todo)}")
    if not todo:
        print("nothing to do")
        return 0

    queue: asyncio.Queue = asyncio.Queue()
    for item in todo:
        queue.put_nowait(item)
    for _ in range(CONCURRENCY):
        queue.put_nowait(None)

    stats = {"cached": 0, "decode_failed": 0, "write_failed": 0, "download_failed": 0}
    client = Yii2HttpClient()
    await asyncio.gather(*(worker(i, queue, client, stats) for i in range(CONCURRENCY)))

    print(f"\ndone: {stats}")
    print(f"cached files: {len(list(out_dir.glob('*.jpg')))} in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
