"""Outgoing email over SMTP (stdlib smtplib). Settings come from .env:
SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_STARTTLS (default true).
Never log message bodies: they can contain a password.
"""

from __future__ import annotations

import os
import smtplib
from collections.abc import Sequence
from email.message import EmailMessage


class MailError(Exception):
    pass


def is_configured() -> bool:
    return bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_FROM"))


def send(
    to: str,
    subject: str,
    body: str,
    calendar: bytes | None = None,
    attachments: Sequence[tuple[str, str, bytes]] = (),
) -> None:
    """calendar: an .ics file attached as meeting.ics (opens in Outlook, Apple or Google Calendar).
    attachments: (file name, content type, data) for each file the sender chose."""
    if not is_configured():
        raise MailError("The app cannot send emails yet.")
    msg = EmailMessage()
    msg["From"] = os.environ["SMTP_FROM"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if calendar is not None:
        msg.add_attachment(calendar, maintype="text", subtype="calendar", filename="meeting.ics")
    for name, ctype, data in attachments:
        maintype, _, subtype = ctype.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=name)
    port = int(os.environ.get("SMTP_PORT", "587"))
    try:
        with smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=15) as smtp:
            if os.environ.get("SMTP_STARTTLS", "true").lower() == "true":
                smtp.starttls()
            if os.environ.get("SMTP_USER"):
                smtp.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        raise MailError("The email could not be sent. Try again later.") from e


def account_email(name: str, email: str, password: str, reset: bool = False) -> tuple[str, str]:
    url = os.environ.get("APP_URL", "https://ctlai.ctleng.com/ctl-board/")
    subject = "Your CTL Board Meeting password was reset" if reset else "Your CTL Board Meeting account"
    opening = (
        "The board secretary or chair has reset your password for the CTL Board Meeting app."
        if reset
        else "An account has been created for you on the CTL Board Meeting app."
    )
    body = (
        f"Dear {name},\n\n{opening}\n\n"
        f"Sign in at: {url}\n"
        f"Email: {email}\n"
        f"Password: {password}\n\n"
        "After you sign in, please choose your own password under Settings.\n\n"
        "CTL Engineering board secretary\n"
    )
    return subject, body
