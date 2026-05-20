"""Report generation Celery tasks — PDF/Excel/CSV.

Uses WeasyPrint for PDF, openpyxl for XLSX, csv stdlib for CSV.
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from loguru import logger

from celery_app import celery_app


STORAGE_PATH = Path(os.getenv("STORAGE_LOCAL_PATH", "/var/storage/sas"))
REPORTS_DIR = STORAGE_PATH / "reports"


@celery_app.task(name="tasks.reports.generate", bind=True, max_retries=2)
def generate(self, job_id: str, payload_json: str) -> dict[str, Any]:  # noqa: ANN001
    """Generate report based on payload.

    Payload: ReportRequest model JSON (date_from, date_to, format, filters).
    """
    payload = json.loads(payload_json)
    logger.bind(job_id=job_id, format=payload["format"]).info("report generation started")

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    try:
        # Update status to 'running' in Redis (10%)
        _update_status(job_id, status="running", progress=10)

        # Fetch attendance data (Phase 2 — replace with real DB query)
        rows = _fetch_attendance_rows(payload)
        _update_status(job_id, progress=50)

        # Generate file based on format
        fmt = payload["format"]
        if fmt == "csv":
            file_path = _generate_csv(job_id, rows)
        elif fmt == "xlsx":
            file_path = _generate_xlsx(job_id, rows)
        elif fmt == "pdf":
            file_path = _generate_pdf(job_id, rows, payload)
        else:
            raise ValueError(f"Unsupported format: {fmt}")

        download_url = f"/storage/reports/{file_path.name}"
        _update_status(
            job_id,
            status="complete",
            progress=100,
            download_url=download_url,
            completed_at=datetime.utcnow().isoformat(),
        )

        logger.bind(job_id=job_id, file=str(file_path)).info("report ready")
        return {"job_id": job_id, "file": str(file_path), "url": download_url}

    except Exception as exc:
        logger.exception("report generation failed")
        _update_status(job_id, status="failed", error=str(exc))
        raise self.retry(exc=exc, countdown=10) from exc


def _update_status(job_id: str, **fields: Any) -> None:
    """Update job status in Redis (synchronous via redis-py)."""
    import redis

    r = redis.Redis(
        host=os.getenv("REDIS_HOST", "localhost"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        decode_responses=False,
    )
    key = f"sas:report:{job_id}"
    r.hset(key, mapping={k: str(v) for k, v in fields.items()})


def _fetch_attendance_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Fetch attendance rows from DB based on filters.

    Phase 2 stub: returns example rows.
    Full impl: psycopg2 sync query OR async via asyncio.run(...).
    """
    # TODO Phase 2: real SQL query
    return [
        {
            "user_id": 12345,
            "full_name": "Aliyev Akmal Bahodirovich",
            "role": "student",
            "date": payload.get("date_from"),
            "first_seen": "09:05:23",
            "last_seen": "09:05:23",
            "events": 1,
            "department": "Dasturiy injiniring",
            "group": "PI-3-21",
        }
    ]


def _generate_csv(job_id: str, rows: list[dict[str, Any]]) -> Path:
    """Generate CSV file."""
    path = REPORTS_DIR / f"report_{job_id}.csv"
    if not rows:
        path.write_text("no data\n")
        return path

    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return path


def _generate_xlsx(job_id: str, rows: list[dict[str, Any]]) -> Path:
    """Generate Excel file."""
    try:
        from openpyxl import Workbook
    except ImportError:
        # Fallback to CSV if openpyxl not installed
        logger.warning("openpyxl not installed, fallback to CSV")
        return _generate_csv(job_id, rows)

    path = REPORTS_DIR / f"report_{job_id}.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"

    if not rows:
        ws.append(["no data"])
    else:
        headers = list(rows[0].keys())
        ws.append(headers)
        for row in rows:
            ws.append([row.get(h, "") for h in headers])

        # Style header
        from openpyxl.styles import Font, PatternFill

        header_fill = PatternFill(start_color="3B82F6", end_color="3B82F6", fill_type="solid")
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill

    wb.save(path)
    return path


def _generate_pdf(job_id: str, rows: list[dict[str, Any]], payload: dict[str, Any]) -> Path:
    """Generate PDF report."""
    path = REPORTS_DIR / f"report_{job_id}.pdf"

    try:
        from weasyprint import HTML
    except ImportError:
        # Fallback: write as HTML
        logger.warning("weasyprint not installed, fallback to HTML")
        html_path = REPORTS_DIR / f"report_{job_id}.html"
        html_path.write_text(_html_template(rows, payload), encoding="utf-8")
        return html_path

    HTML(string=_html_template(rows, payload)).write_pdf(str(path))
    return path


def _html_template(rows: list[dict[str, Any]], payload: dict[str, Any]) -> str:
    """Minimal Apple-styled HTML template for PDF."""
    headers = list(rows[0].keys()) if rows else []
    rows_html = "".join(
        "<tr>"
        + "".join(f"<td>{r.get(h, '')}</td>" for h in headers)
        + "</tr>"
        for r in rows
    )
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>SAS Attendance Report</title>
<style>
  body {{ font-family: -apple-system, sans-serif; padding: 2cm; color: #1a1a1a; }}
  h1 {{ font-size: 24pt; margin-bottom: 0.5cm; }}
  .meta {{ color: #6b7280; font-size: 11pt; margin-bottom: 1cm; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 10pt; }}
  th {{ background: #3b82f6; color: white; text-align: left; padding: 8pt; }}
  td {{ padding: 6pt 8pt; border-bottom: 1pt solid #e5e7eb; }}
  tr:nth-child(even) td {{ background: #f9fafb; }}
</style>
</head>
<body>
  <h1>Sammu Attendance Report</h1>
  <div class="meta">
    Period: {payload.get('date_from')} → {payload.get('date_to') or payload.get('date_from')}<br>
    Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}<br>
    Total records: {len(rows)}
  </div>
  <table>
    <thead><tr>{''.join(f'<th>{h}</th>' for h in headers)}</tr></thead>
    <tbody>{rows_html}</tbody>
  </table>
</body>
</html>
"""
