"""Outgoing mail for verification and password-reset links.

Production sets `HOTM_SMTP_HOST` and the related values in `.env`. With no
SMTP host, messages are appended to `HOTM_MAIL_LOG` so a development machine
can copy the link; that log is not a substitute for delivery.
"""
from __future__ import annotations

import json
import smtplib
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from .config import settings


class MailError(RuntimeError):
    pass


def _record(to: str, subject: str, body: str) -> None:
    path: Path = settings.mail_log
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"=== {stamp} ===\nTo: {to}\nSubject: {subject}\n\n{body}\n\n")
    except OSError as error:
        # The production code directory is read-only under systemd; a failed
        # relay must still leave a trace in the journal rather than crash.
        print(f"[mail:{to}] {subject} (log write failed: {error})")
        print(body)
    else:
        print(f"[mail:{to}] {subject}")


def send_mail(to: str, subject: str, body: str) -> None:
    if settings.mail_url:
        request = urllib.request.Request(
            settings.mail_url,
            data=json.dumps({"to": to, "subject": subject, "body": body}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-HOTM-Mail-Secret": settings.mail_secret,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                if response.status != 200:
                    raise MailError(f"mail relay returned {response.status}")
        except Exception as error:  # noqa: BLE001
            _record(to, subject, body)
            raise MailError(f"mail relay failed: {error}") from error
        return

    if not settings.smtp_host:
        _record(to, subject, body)
        return

    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    try:
        if settings.smtp_security == "ssl":
            client = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20)
        else:
            client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
        with client:
            if settings.smtp_security == "starttls":
                client.starttls()
            if settings.smtp_user:
                client.login(settings.smtp_user, settings.smtp_password)
            client.send_message(message)
    except Exception as error:  # noqa: BLE001 - the message is what matters
        _record(to, subject, body)
        raise MailError(f"SMTP send failed: {error}") from error


def send_verification(to: str, name: str, token: str) -> None:
    link = f"{settings.ui_url}/?verify={token}"
    send_mail(
        to,
        "Verify your Here On The Map email",
        (
            f"Hello {name},\n\n"
            "Confirm your email address for Here On The Map by opening this link:\n\n"
            f"{link}\n\n"
            "The link expires in 24 hours. If you did not create an account, "
            "you can ignore this message.\n"
        ),
    )


def send_reset(to: str, name: str, token: str) -> None:
    link = f"{settings.ui_url}/?reset={token}"
    send_mail(
        to,
        "Reset your Here On The Map password",
        (
            f"Hello {name},\n\n"
            "Open this link to choose a new password:\n\n"
            f"{link}\n\n"
            "The link expires in one hour. If you did not ask for a reset, "
            "you can ignore this message.\n"
        ),
    )


def send_contact(to: str, body: str, pin_title: str = "") -> None:
    """Deliver one message from the map's contact form.

    The form itself does not ask for the sender's address, so the body is the
    only identity it carries. A pin title in the subject lets the owner see at
    a glance which story a future pin message is about.
    """
    subject = "Here On The Map: new message"
    about = ""
    if pin_title:
        title = " ".join(pin_title.split())[:100]
        subject = f"Here On The Map: message about {title}"
        about = f" about the pin '{title}'"
    send_mail(
        to,
        subject,
        (
            f"A reader sent this message{about} from the map:\n\n"
            f"{body}\n\n"
            "This came from the contact form on Here On The Map. The form does "
            "not ask for a reply address, so the message may not have one.\n"
        ),
    )
