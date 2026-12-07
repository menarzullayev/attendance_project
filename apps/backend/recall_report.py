"""Turn the rejected-face sample into a recall estimate.

Review verdicts answer "of what we recorded, how much was right" — precision.
This answers the other half: of the people who walked past, how many never got
recorded at all. It works by taking the sampled gated faces, asking who each
one resembles, and checking whether that person has a visit that day.

    ATTENDANCE_HOME=... ATTENDANCE_ENV_FILE=in.env .venv/bin/python recall_report.py [YYYY-MM-DD]

Requires AI_LOG_REJECTIONS=true to have been running for the day in question.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config.settings import get_settings

# A gated face has to look like *someone* before it counts as a missed person;
# below this it is more likely a bystander, a poster or a bad crop.
MATCH_FLOOR = 0.45


def main() -> int:
    day = sys.argv[1] if len(sys.argv) > 1 else None
    settings = get_settings()
    c = sqlite3.connect(f"file:{settings.DB_PATH}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row

    if day is None:
        row = c.execute("SELECT MAX(substr(seen_at,1,10)) d FROM rejected_faces").fetchone()
        day = row["d"] if row and row["d"] else None
    if not day:
        print("rejected_faces bo'sh — AI_LOG_REJECTIONS=true qilib worker'ni qayta ishga tushiring")
        return 1

    like = day + "%"
    print("=" * 70)
    print(f"RECALL HISOBOTI — {day}")
    print("=" * 70)

    total = c.execute(
        "SELECT COUNT(*) n FROM rejected_faces WHERE seen_at LIKE ?", (like,)
    ).fetchone()["n"]
    if not total:
        print(f"{day} uchun namuna yo'q")
        return 1

    rate = (
        c.execute(
            "SELECT AVG(sample_rate) r FROM rejected_faces WHERE seen_at LIKE ?", (like,)
        ).fetchone()["r"]
        or 1.0
    )

    print(f"\nnamunadagi rad etilgan yuzlar : {total}")
    print(f"namuna ulushi                 : {rate:.1%}")
    print(f"taxminiy jami rad etilgan     : {int(total / rate):,}".replace(",", " "))

    print("\nsabab bo'yicha:")
    for r in c.execute(
        "SELECT reason, COUNT(*) n, AVG(face_px) px, AVG(frontality) f, AVG(similarity) s"
        " FROM rejected_faces WHERE seen_at LIKE ? GROUP BY reason ORDER BY n DESC",
        (like,),
    ):
        print(
            f"  {r['reason']:<12s} {r['n']:>6d}   o'rt: px={r['px']:.0f}"
            f" front={r['f']:.2f} sim={r['s']:.3f}"
        )

    # People a gated face pointed at, split by whether they were recorded that day.
    rows = c.execute(
        "SELECT matched_user_id uid, matched_name nm, COUNT(*) n, MAX(similarity) best"
        " FROM rejected_faces"
        " WHERE seen_at LIKE ? AND matched_user_id IS NOT NULL AND similarity >= ?"
        " GROUP BY uid, nm ORDER BY n DESC",
        (like, MATCH_FLOOR),
    ).fetchall()

    recorded = {
        r["user_id"]
        for r in c.execute(
            "SELECT DISTINCT user_id FROM recognition_events WHERE seen_at LIKE ?", (like,)
        )
    }
    missed = [r for r in rows if r["uid"] not in recorded]
    also_recorded = [r for r in rows if r["uid"] in recorded]

    print("\n" + "-" * 70)
    print(f"KIMLAR RAD ETILDI (similarity >= {MATCH_FLOOR})")
    print("-" * 70)
    print(f"  yozilgan odamlar (o'sha kuni)          : {len(recorded)}")
    print(f"  rad etilganlar orasida tanilgan odam   : {len(rows)}")
    print(f"    · baribir yozilgan (muammo yo'q)     : {len(also_recorded)}")
    print(f"    · UMUMAN YOZILMAGAN                  : {len(missed)}  ← yo'qotilgan")

    denom = len(recorded) + len(missed)
    if denom:
        print(
            f"\n  TAXMINIY RECALL: {100.0 * len(recorded) / denom:.1f}%"
            f"   ({len(recorded)} / {denom})"
        )
        print("  (namuna asosida — haqiqiy raqam biroz pastroq, chunki namunaga")
        print("   tushmagan odamlar hisobga olinmagan)")

    if missed:
        print("\n  yo'qotilgan odamlar (eng ko'p uchraganlari):")
        for r in missed[:15]:
            print(
                f"    {(r['nm'] or str(r['uid']))[:34]:<34} {r['n']:>3d} marta,"
                f" eng yaxshi sim={r['best']:.3f}"
            )

    print("\n" + "-" * 70)
    print("QAYSI CHEGARA QANCHA ODAMNI QAYTARADI")
    print("-" * 70)
    for px in (40, 42, 44, 46, 48):
        back = c.execute(
            "SELECT COUNT(DISTINCT matched_user_id) n FROM rejected_faces"
            " WHERE seen_at LIKE ? AND reason='too_small' AND similarity >= ?"
            " AND face_px >= ? AND matched_user_id NOT IN"
            " (SELECT user_id FROM recognition_events WHERE seen_at LIKE ?)",
            (like, MATCH_FLOOR, px, like),
        ).fetchone()["n"]
        print(f"  AI_MIN_FACE_PX={px:>3d}  →  {back} ta yo'qotilgan odam qaytadi")
    for fr in (0.05, 0.10, 0.15, 0.20):
        back = c.execute(
            "SELECT COUNT(DISTINCT matched_user_id) n FROM rejected_faces"
            " WHERE seen_at LIKE ? AND reason='not_frontal' AND similarity >= ?"
            " AND frontality >= ? AND matched_user_id NOT IN"
            " (SELECT user_id FROM recognition_events WHERE seen_at LIKE ?)",
            (like, MATCH_FLOOR, fr, like),
        ).fetchone()["n"]
        print(f"  FRONTALITY={fr:.2f}     →  {back} ta yo'qotilgan odam qaytadi")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
