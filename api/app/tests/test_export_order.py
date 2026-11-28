"""Excel rows follow the class roll: batch, then stream, then number."""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace

from openpyxl import load_workbook

from app.export import build_xlsx
from app.regex_utils import reg_sort_key


def _ordered(regs: list[str]) -> list[str]:
    return sorted(regs, key=reg_sort_key)


def test_batches_come_first_then_stream_then_number():
    regs = [
        "26BCE10056",
        "24BCE10056",
        "23BCE10001",
        "23BAI10056",
        "25BAI10010",
        "24BAI10059",
    ]
    assert _ordered(regs) == [
        "23BAI10056",  # 23 batch, stream BAI before BCE
        "23BCE10001",
        "24BAI10059",  # then the whole 24 batch
        "24BCE10056",
        "25BAI10010",  # then 25
        "26BCE10056",  # then 26
    ]


def test_numbers_sort_numerically_not_as_text():
    assert _ordered(["24BCE10001", "24BCE9999", "24BCE10059"]) == [
        "24BCE9999",
        "24BCE10001",
        "24BCE10059",
    ]


def test_lower_case_and_unusual_rows_are_handled():
    assert [reg.upper() for reg in _ordered(["not-a-reg", "24bce10851"])] == [
        "24BCE10851",
        "NOT-A-REG",
    ]


def test_export_writes_rows_in_roll_order():
    session = SimpleNamespace(
        id="11111111-2222-3333-4444-555555555555",
        started_at=None,
        ended_at=None,
        late_after_minutes=10,
    )
    course = SimpleNamespace(code="CSE2001", title="Data Structures")
    rows = [
        {"reg_no": "26BCE10056", "status": "present", "marked_at": None},
        {"reg_no": "24BCE10056", "status": "present", "marked_at": None},
        {"reg_no": "23BAI10056", "status": "late", "marked_at": None},
    ]

    workbook = load_workbook(BytesIO(build_xlsx(session, course, rows)))
    sheet = workbook["Attendance"]
    assert [cell.value for cell in sheet[1]][0] == "Reg No"
    assert [sheet.cell(row=index, column=1).value for index in (2, 3, 4)] == [
        "23BAI10056",
        "24BCE10056",
        "26BCE10056",
    ]
