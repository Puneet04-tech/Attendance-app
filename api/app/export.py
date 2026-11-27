"""Excel (.xlsx) generation with openpyxl.

Never written live: the workbook is built on demand from database rows, so
concurrent scans can never corrupt a file.
"""

from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADERS = ["Reg No", "Name", "Email", "Time", "Status", "Method", "Flagged"]
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"

_HEADER_FILL = PatternFill("solid", fgColor="1E293B")
_HEADER_FONT = Font(bold=True, color="FFFFFF")


def _fmt(dt) -> str:
    return dt.strftime(TIMESTAMP_FORMAT) if dt else ""


def build_xlsx(session, course, rows: list[dict]) -> bytes:
    """Return an .xlsx workbook for one class session."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"
    ws.append(HEADERS)
    for cell in ws[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="left")

    for row in rows:
        ws.append(
            [
                row["reg_no"],
                row.get("name", ""),
                row.get("email", ""),
                row.get("marked_at", "").replace("T", " ").replace("Z", "")[:19],
                row.get("status", ""),
                row.get("method", "qr"),
                "yes" if row.get("flagged") else "no",
            ]
        )

    widths = [16, 26, 40, 20, 12, 12, 10]
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width
    ws.freeze_panes = "A2"
    if ws.max_row > 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{ws.max_row}"

    summary = wb.create_sheet("Summary")
    present = sum(1 for row in rows if row.get("status") == "present")
    late = sum(1 for row in rows if row.get("status") == "late")
    flagged = sum(1 for row in rows if row.get("flagged"))
    summary_rows = [
        ("Course", f"{course.code} - {course.title}" if course else ""),
        ("Session ID", session.id),
        ("Started", _fmt(session.started_at)),
        ("Ended", _fmt(session.ended_at) or "still live"),
        ("Late after (min)", session.late_after_minutes),
        ("Marked total", len(rows)),
        ("Present", present),
        ("Late", late),
        ("Flagged", flagged),
        ("Generated", _fmt(None) or __import__("datetime").datetime.now().strftime(TIMESTAMP_FORMAT)),
    ]
    for label, value in summary_rows:
        summary.append([label, value])
    summary.column_dimensions["A"].width = 20
    summary.column_dimensions["B"].width = 46
    for cell in summary["A"]:
        cell.font = Font(bold=True)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def export_filename(session, course) -> str:
    code = (course.code if course else "session").replace(" ", "_")
    stamp = session.started_at.strftime("%Y%m%d-%H%M") if session.started_at else "session"
    return f"attendance-{code}-{stamp}.xlsx"
