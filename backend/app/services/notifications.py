"""In-app and email notifications.

Email delivery is best-effort: a missing configuration or transient email outage
never rolls back a financial ledger transaction.
"""
import logging
import smtplib
from email.message import EmailMessage

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Notification, User

logger = logging.getLogger(__name__)


def send_email_notification(*, to_email: str, subject: str, body: str) -> bool:
    """Send an email via Resend or SMTP if configured. Returns True if sent."""
    if not to_email:
        return False

    if settings.resend_api_key:
        try:
            with httpx.Client(timeout=10) as client:
                resp = client.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {settings.resend_api_key}"},
                    json={
                        "from": settings.email_from,
                        "to": [to_email],
                        "subject": subject,
                        "text": body,
                    },
                )
            if resp.status_code < 400:
                return True
            logger.warning("Resend email failed with HTTP %s", resp.status_code)
        except httpx.HTTPError as exc:
            logger.warning("Resend email error: %s", exc)
        return False

    if settings.smtp_host:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.email_from
        msg["To"] = to_email
        msg.set_content(body)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                if settings.smtp_user and settings.smtp_password:
                    smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(msg)
            return True
        except Exception as exc:
            logger.warning("SMTP email error: %s", exc)
        return False

    logger.info("Email notification (no provider configured) to=%s subject=%s", to_email, subject)
    return False


def notify_user(
    db: Session,
    *,
    user: User,
    type: str,
    title: str,
    body: str,
    email: bool = True,
) -> Notification:
    """Persist an in-app notification and optionally send an email."""
    notif = Notification(user_id=user.id, type=type, title=title, body=body)
    db.add(notif)
    if email and user.email:
        send_email_notification(to_email=user.email, subject=f"PaySplit: {title}", body=body)
    return notif
