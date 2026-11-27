"""Optional email report (SMTP). Silently skipped when SMTP is not configured."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from email.utils import formatdate

from .config import settings


def email_enabled() -> bool:
    return bool(settings.smtp_host and settings.smtp_user)


def send_report(
    to_email: str,
    subject: str,
    body: str,
    attachment: bytes | None = None,
    attachment_name: str = "attendance.xlsx",
) -> bool:
    """Send the session report. Returns False when SMTP is not configured."""
    if not email_enabled():
        return False

    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to_email
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=True)
    message.set_content(body)

    if attachment is not None:
        message.add_attachment(
            attachment,
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=attachment_name,
        )

    try:
        if settings.smtp_port == 465:
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20) as server:
                server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(message)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
                server.starttls()
                server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(message)
    except Exception:  # pragma: no cover - network dependent
        return False
    return True


def report_body(session, course, counts: dict) -> tuple[str, str]:
    code = f"{course.code} - {course.title}" if course else "class"
    subject = f"Attendance report: {code} ({session.started_at:%d %b %Y})"
    body = (
        f"Course: {code}\n"
        f"Session: {session.id}\n"
        f"Started: {session.started_at:%Y-%m-%d %H:%M:%S} UTC\n"
        f"Ended: {session.ended_at:%Y-%m-%d %H:%M:%S} UTC\n\n"
        f"Marked: {counts.get('marked', 0)}\n"
        f"Present: {counts.get('present', 0)}\n"
        f"Late: {counts.get('late', 0)}\n"
        f"Flagged: {counts.get('flagged', 0)}\n\n"
        "The full list is attached as an .xlsx workbook.\n"
    )
    return subject, body
