"""Outgoing email over any SMTP server (free: your own mailbox's SMTP).

When SMTP is not configured, messages are not sent. In development they are
written to the server log, so password-reset and invitation links can still be
followed; in production only the fact that a message was skipped is logged,
never its contents.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from collections import deque
from email.message import EmailMessage

from ..config import settings

log = logging.getLogger("chaincast.email")

# The last few messages, for tests and local development.
OUTBOX: deque[dict] = deque(maxlen=50)


def send(to: str, subject: str, body: str) -> bool:
    """Send a plain-text email. Returns True when handed to an SMTP server."""
    OUTBOX.append({"to": to, "subject": subject, "body": body})
    if not settings.email_enabled:
        if settings.is_production:
            log.warning("Email delivery is not configured; a message (%s) was not sent", subject)
        else:
            log.warning("Email not configured. Message for %s:\n%s\n%s", to, subject, body)
        return False
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as exc:
        log.error("Sending email failed: %s", exc.__class__.__name__)
        return False
