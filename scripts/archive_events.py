#!/usr/bin/env python3
"""Monthly recognition_events archiver.

Moves events older than 30 days from the main DB into a monthly archive file.
Run by systemd timer: attendance-archive.timer (monthly).

Usage:
    python3 scripts/archive_events.py [--dry-run] [--db-path PATH]
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from loguru import logger


def main() -> None:
    parser = argparse.ArgumentParser(description="Archive old recognition events")
    parser.add_argument("--dry-run", action="store_true", help="Show counts, don't move")
    parser.add_argument("--db-path", default="data/attendance.db")
    parser.add_argument("--archive-dir", default="data/archive")
    parser.add_argument(
        "--retain-days",
        type=int,
        default=30,
        help="Keep events newer than this many days in main DB",
    )
    args = parser.parse_args()

    logger.remove()
    logger.add(sys.stderr, level="INFO", format="{time:HH:mm:ss} | {level} | {message}")

    cutoff = (datetime.now(timezone.utc) - timedelta(days=args.retain_days)).isoformat()
    archive_dir = Path(args.archive_dir)
    archive_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc)
    archive_path = archive_dir / f"attendance_{now:%Y_%m}.db"

    src = sqlite3.connect(args.db_path)
    src.execute("PRAGMA busy_timeout=10000")

    count = src.execute(
        "SELECT COUNT(*) FROM recognition_events WHERE seen_at < ?", (cutoff,)
    ).fetchone()[0]

    logger.info(f"cutoff={cutoff[:10]} | rows_to_archive={count}")

    if count == 0:
        logger.info("Nothing to archive.")
        src.close()
        return

    if args.dry_run:
        logger.info("dry-run — no changes made.")
        src.close()
        return

    src.execute(f"ATTACH DATABASE '{archive_path}' AS arc")
    src.execute("""
        CREATE TABLE IF NOT EXISTS arc.recognition_events AS
        SELECT * FROM main.recognition_events WHERE 0
    """)
    src.execute(
        """
        INSERT INTO arc.recognition_events
        SELECT * FROM main.recognition_events WHERE seen_at < ?
    """,
        (cutoff,),
    )
    deleted = src.execute(
        "DELETE FROM main.recognition_events WHERE seen_at < ?", (cutoff,)
    ).rowcount
    src.execute("VACUUM")
    src.commit()
    src.execute("DETACH DATABASE arc")
    src.close()

    logger.info(f"moved {deleted} rows → {archive_path}")


if __name__ == "__main__":
    main()
