"""Teacher-managed accounts.

A teacher can create a login for a colleague (teacher role) or for a student
without waiting for an admin portal: paste the institute email and the account
exists, so the person can sign in straight away. Students who are on a subject
roster are listed back for reference.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import pretty_name, require_teacher
from ..config import settings
from ..db import get_db
from ..models import Course, Enrollment, User
from ..regex_utils import extract_reg_no
from ..schemas import AccountCreateIn
from ..serializers import user_out

router = APIRouter(prefix="/api", tags=["accounts"])


def _roster_regs(db: Session, teacher: User) -> list[str]:
    """Registration numbers on every subject this teacher owns."""
    course_ids = [
        course_id
        for (course_id,) in db.query(Course.id).filter(Course.teacher_id == teacher.id).all()
    ]
    if not course_ids:
        return []
    return [
        reg_no
        for (reg_no,) in db.query(Enrollment.reg_no)
        .filter(Enrollment.course_id.in_(course_ids))
        .distinct()
        .all()
    ]


@router.get("/accounts")
def list_accounts(
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    """Teachers, plus the students enrolled in this teacher's subjects."""
    teachers = db.query(User).filter(User.role == "teacher").order_by(User.email).all()
    regs = _roster_regs(db, user)
    students = (
        db.query(User).filter(User.reg_no.in_(regs)).order_by(User.reg_no).all() if regs else []
    )
    return {
        "teachers": [user_out(teacher) for teacher in teachers],
        "students": [user_out(student) for student in students],
    }


@router.post("/accounts", status_code=status.HTTP_201_CREATED)
def create_account(
    body: AccountCreateIn,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    """Create a teacher or student login from an institute email address."""
    email = body.email.strip().lower()
    domain = settings.allowed_domain
    if not email.endswith("@" + domain):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Use an @{domain} email address",
        )
    existing = db.query(User).filter(func.lower(User.email) == email).first()
    if existing is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{email} already has a {existing.role} account",
        )

    name = body.name.strip() or pretty_name(email)
    if body.role == "teacher":
        account = User(email=email, name=name, role="teacher", reg_no=None)
    else:
        reg_no = extract_reg_no(email)
        if not reg_no:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "A student email must contain the registration number, "
                f"e.g. puneet.24BCE10851@{domain}",
            )
        clash = db.query(User).filter(User.reg_no == reg_no).first()
        if clash is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"{reg_no} is already linked to {clash.email}",
            )
        account = User(email=email, name=name, role="student", reg_no=reg_no)

    db.add(account)
    db.commit()
    db.refresh(account)
    return user_out(account)
