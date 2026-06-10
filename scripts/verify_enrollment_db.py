#!/usr/bin/env python3
"""Verify Yii2 enrollment results in local SQLite."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("ATTENDANCE_HOME", Path(__file__).resolve().parent.parent))
BACKEND = ROOT / "apps" / "backend"

os.environ.setdefault("ATTENDANCE_HOME", str(ROOT))
os.environ.setdefault("DB_PATH", str(ROOT / "data" / "attendance.db"))
sys.path.insert(0, str(BACKEND))

from infrastructure.ai_db import (  # noqa: E402
    count_enrollment_pending,
    count_users_total,
    count_users_with_embedding,
    count_users_with_photo,
    enrollment_status_breakdown,
    sample_enrolled_users,
)


def main() -> None:
    db_path = ROOT / "data" / "attendance.db"
    if not db_path.is_file():
        print(f"FAIL: database not found: {db_path}")
        sys.exit(1)

    total = count_users_total()
    with_photo = count_users_with_photo()
    with_embedding = count_users_with_embedding()
    pending_emb = count_enrollment_pending()

    print("=== Enrollment DB verification ===")
    print(f"total_users:      {total}")
    print(f"with_photo_url:   {with_photo}")
    print(f"with_embedding:   {with_embedding}")
    print("by_status:")
    for status, count in enrollment_status_breakdown():
        print(f"  {status}: {count}")

    print("\nSample enrolled users:")
    for s in sample_enrolled_users(5):
        name = (s.get("full_name") or "")[:30]
        print(
            f"  id={s['id']} {name} "
            f"status={s['enrollment_status']} url={s['has_url']} "
            f"emb={s['emb_bytes']}B"
        )

    ok = total >= 1000 and with_photo >= 1000 and with_embedding >= 1000
    print()
    if ok:
        print(f"OK: {with_embedding}+ users with photo_url + embedding")
    else:
        print(
            f"INCOMPLETE: expected 1000+ enrolled; "
            f"got total={total} photo_url={with_photo} embedding={with_embedding} "
            f"pending={pending_emb}"
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
