"""Demo data so a fresh checkout is immediately usable.

150 students on a roster makes the live counter read "x / 150" exactly like the
design document describes. Disable with ``DEMO_SEED=0``.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from .config import settings
from .models import Course, Enrollment, User

DEMO_TEACHER = "prof.sharma@vitbhopal.ac.in"

DEMO_STUDENTS = [
    ("puneet.24BCE10851@vitbhopal.ac.in", "Puneet"),
    ("rahul.kumar.23BAI10123@vitbhopal.ac.in", "Rahul Kumar"),
]

_FIRST_NAMES = [
    "puneet", "rahul", "ananya", "arjun", "shreya",
    "karan", "ishita", "rohan", "neha", "vikram",
    "priya", "aditya", "tanvi", "manav", "sanya",
]
_LAST_NAMES = [
    "sharma", "kumar", "patel", "reddy", "nair",
    "iyer", "gupta", "singh", "mehta", "verma",
]


def _generated_students(count: int) -> list[tuple[str, str]]:
    students: list[tuple[str, str]] = []
    serial = 11001
    for first in _FIRST_NAMES:
        for last in _LAST_NAMES:
            if len(students) >= count:
                return students
            reg_no = f"24BCE{serial}"
            students.append((f"{first}.{last}.{reg_no}@vitbhopal.ac.in", f"{first.title()} {last.title()}"))
            serial += 1
    return students


def demo_roster() -> list[tuple[str, str]]:
    target = 150
    students = list(DEMO_STUDENTS)
    students.extend(_generated_students(target - len(students)))
    return students[:target]


def seed_demo_data(db: Session) -> bool:
    """Create the demo teacher, two courses and a 150-student roster once."""
    if not settings.demo_seed:
        return False
    if db.query(User).count() > 0:
        return False

    teacher = User(email=DEMO_TEACHER, name="Prof. Sharma", role="teacher", reg_no=None)
    db.add(teacher)
    db.flush()

    courses = [
        Course(code="CSE2001", title="Operating Systems", teacher_id=teacher.id),
        Course(code="CSE2005", title="Database Systems", teacher_id=teacher.id),
    ]
    db.add_all(courses)
    db.flush()

    roster = demo_roster()
    for email, name in roster:
        normalised = email.lower()
        reg_no = normalised.split("@")[0].rsplit(".", 1)[-1].upper()
        db.add(User(email=normalised, name=name, role="student", reg_no=reg_no))

    db.add_all(
        [Enrollment(course_id=courses[0].id, reg_no=email.split("@")[0].rsplit(".", 1)[-1].upper()) for email, _ in roster]
    )
    db.add_all(
        [
            Enrollment(course_id=courses[1].id, reg_no=email.split("@")[0].rsplit(".", 1)[-1].upper())
            for email, _ in roster[:60]
        ]
    )
    db.commit()
    return True
