"""Seed the `cameras` table with the local test camera(s).

In production, cameras are registered via the admin UI / Yii2 sync. For
development we just write directly into the table so the multi-camera
pipeline has something to iterate over.

Run:
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/seed_cameras.py \
    --rtsp 'rtsp://USER:PASSWORD@CAMERA_IP:554/live/device0/channel0/stream0' \
    --name 'WS-I4N1C1 (office)' --location 'Office front desk'

Or:
  python scripts/seed_cameras.py --from-env  # read from CAMERA_SOURCE env
"""

from __future__ import annotations

import argparse
import os
import sys

import psycopg


def _conninfo() -> str:
    return (
        f"host={os.getenv('DB_HOST', 'localhost')} "
        f"port={os.getenv('DB_PORT', '5434')} "
        f"dbname={os.getenv('DB_NAME', 'attendance')} "
        f"user={os.getenv('DB_USER', 'attendance_dev')} "
        f"password={os.getenv('DB_PASSWORD', 'devpass')}"
    )


def upsert_camera(name: str, location: str, rtsp_url: str) -> int:
    """Insert (or refresh URL of) a camera. Returns its id."""
    with psycopg.connect(_conninfo()) as conn, conn.cursor() as cur:
        # Match by name; refresh URL/location if it already exists
        cur.execute(
            """
            INSERT INTO cameras (name, location, rtsp_url, status)
            VALUES (%s, %s, %s, 'active')
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            (name, location, rtsp_url),
        )
        row = cur.fetchone()
        if row is not None:
            conn.commit()
            return int(row[0])
        # ON CONFLICT path: find existing by name
        cur.execute("SELECT id FROM cameras WHERE name = %s", (name,))
        existing = cur.fetchone()
        if existing is None:
            # Unique constraint not on name — just insert without conflict guard
            cur.execute(
                """
                INSERT INTO cameras (name, location, rtsp_url, status)
                VALUES (%s, %s, %s, 'active')
                RETURNING id
                """,
                (name, location, rtsp_url),
            )
            row = cur.fetchone()
            conn.commit()
            return int(row[0])  # type: ignore[index]
        cur.execute(
            "UPDATE cameras SET rtsp_url = %s, location = %s, status = 'active' "
            "WHERE id = %s",
            (rtsp_url, location, int(existing[0])),
        )
        conn.commit()
        return int(existing[0])


def list_cameras() -> list[dict]:
    with psycopg.connect(_conninfo()) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, name, location, rtsp_url, status FROM cameras ORDER BY id"
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rtsp", default=os.environ.get("CAMERA_SOURCE"))
    parser.add_argument("--name", default="Office camera #1")
    parser.add_argument("--location", default="Office")
    parser.add_argument("--from-env", action="store_true",
                        help="Read RTSP URL from CAMERA_SOURCE env var")
    parser.add_argument("--list", action="store_true",
                        help="List registered cameras and exit")
    args = parser.parse_args()

    if args.list:
        cams = list_cameras()
        print(f"\nRegistered cameras: {len(cams)}\n")
        for c in cams:
            url_masked = c["rtsp_url"]
            if url_masked and "@" in url_masked:
                # mask credentials
                proto, rest = url_masked.split("://", 1)
                if "@" in rest:
                    _creds, host = rest.split("@", 1)
                    url_masked = f"{proto}://***@{host}"
            print(f"  id={c['id']:3d}  {c['name']:30s}  {c['status']:8s}  {url_masked}")
        return 0

    if not args.rtsp:
        sys.exit("--rtsp <URL> or CAMERA_SOURCE env required")

    cam_id = upsert_camera(args.name, args.location, args.rtsp)
    print(f"✓ Camera id={cam_id}  name={args.name!r}  location={args.location!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
