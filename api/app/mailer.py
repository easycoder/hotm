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


def send_contact(
    to: str,
    body: str,
    pin_title: str = "",
    sender_name: str = "",
    sender_email: str = "",
    sender_id: int | None = None,
) -> None:
    """Deliver one message from the map's contact form.

    A signed-in sender's account details are put in the message so the owner
    can reply. An anonymous sender has no account, and the note says so rather
    than implying the address is missing by mistake.
    """
    clean_name = " ".join(sender_name.split())[:80]
    if sender_id is None:
        sender = "Anonymous (not signed in)"
        reply_note = (
            "The sender was not signed in, so there is no account to reply to; "
            "they may have included an address in the message."
        )
    else:
        sender = f"{clean_name} <{sender_email}> (user #{sender_id})"
        reply_note = "The sender's name and email are from their account."

    subject = "Here On The Map: new message"
    about = ""
    if pin_title:
        title = " ".join(pin_title.split())[:100]
        subject = f"Here On The Map: message about {title}"
        about = f" about the pin '{title}'"
    elif clean_name:
        subject = f"Here On The Map: message from {clean_name}"

    send_mail(
        to,
        subject,
        (
            f"A reader sent this message{about} from the map.\n\n"
            f"Sender: {sender}\n\n"
            f"{body}\n\n"
            "This came from the contact form on Here On The Map. "
            f"{reply_note}\n"
        ),
    )


def send_report(
    to: str,
    pin_title: str,
    reason: str,
    reporter_name: str,
    reporter_email: str,
    reporter_id: int,
    pin_id: int,
) -> None:
    """Deliver a complaint to the map's admin."""
    title = " ".join((pin_title or "").split())[:100]
    clean_name = " ".join((reporter_name or "").split())[:80]
    send_mail(
        to,
        f"Here On The Map: report about {title or 'a pin'}",
        (
            "A reader reported a pin on Here On The Map.\n\n"
            f"Pin: {title or '(no title)'} (#{pin_id})\n"
            f"Reporter: {clean_name} <{reporter_email}> (user #{reporter_id})\n\n"
            f"{reason}\n\n"
            "Open the Reports viewer in the app to investigate this report.\n"
        ),
    )


def send_email_change(to: str, name: str, token: str) -> None:
    link = f"{settings.ui_url}/?email={token}"
    send_mail(
        to,
        "Confirm your new Here On The Map email",
        (
            f"Hello {name},\n\n"
            "Open this link to move your Here On The Map account to this "
            "address:\n\n"
            f"{link}\n\n"
            "The link expires in 24 hours. Your current address keeps working "
            "until you open it. If you did not ask for this, ignore this message.\n"
        ),
    )


def send_email_changed(to: str, name: str, new_email: str) -> None:
    send_mail(
        to,
        "Your Here On The Map email was changed",
        (
            f"Hello {name},\n\n"
            "The email address on your Here On The Map account has been changed "
            f"to {new_email}.\n\n"
            "If you did not do this, contact the person who runs the map.\n"
        ),
    )
