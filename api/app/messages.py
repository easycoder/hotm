"""Messages from the map's contact form.

The form does not require an account: it carries a body and, for a future pin
message, an optional pin id. When the sender is signed in, their user id, name
and email are snapshotted with the message so the admin can reply. A row is
written before any mail is attempted, so a mail failure loses nothing; the
admin inbox at `GET /admin/messages` can still read it. Rate limiting is
in-process, like the auth endpoints, because one uvicorn worker serves this
app.
"""
from __future__ import annotations

import sqlite3
import time

from fastapi import APIRouter, HTTPException, Request

from .config import settings
from .deps import Admin, CurrentUser, DB
from .mailer import MailError, send_contact
from .models import MessageIn, MessageOut, Ok

router = APIRouter()

MAX_MESSAGE = 2000

_attempts: dict[str, list[float]] = {}


def _allow(request: Request, limit: int = 3, window: int = 600) -> None:
    key = request.client.host if request.client else "unknown"
    now = time.time()
    bucket = [stamp for stamp in _attempts.get(key, []) if now - stamp < window]
    if len(bucket) >= limit:
        raise HTTPException(
            status_code=429,
            detail="Too many messages; please wait a few minutes",
        )
    bucket.append(now)
    _attempts[key] = bucket


def _admin_email(conn: sqlite3.Connection) -> str:
    if settings.admin_alert_email:
        return settings.admin_alert_email
    row = conn.execute(
        "SELECT email FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1"
    ).fetchone()
    return row["email"] if row else ""


def _pin_owner(conn: sqlite3.Connection, pin_id: int) -> sqlite3.Row:
    row = conn.execute(
        """
        SELECT p.title, p.private, u.email
          FROM pins p JOIN users u ON u.id = p.user_id
         WHERE p.id = ?
        """,
        (pin_id,),
    ).fetchone()
    # A private pin must not become a way to message its owner by guessing ids.
    if row is None or row["private"]:
        raise HTTPException(status_code=404, detail="No such pin")
    return row


@router.post("/messages", response_model=Ok)
def send_message(
    payload: MessageIn, request: Request, conn: DB, user: CurrentUser
) -> Ok:
    _allow(request)

    body = payload.message.strip()
    if not body:
        raise HTTPException(status_code=400, detail="Write a message before sending.")
    if len(body) > MAX_MESSAGE:
        raise HTTPException(
            status_code=400,
            detail=f"The message must be under {MAX_MESSAGE} characters.",
        )

    pin_title = ""
    if payload.pin_id is None:
        to_email = _admin_email(conn)
    else:
        owner = _pin_owner(conn, payload.pin_id)
        to_email = owner["email"]
        pin_title = owner["title"]

    sender_id = user["id"] if user is not None else None
    sender_name = user["name"] if user is not None else ""
    sender_email = user["email"] if user is not None else ""

    cursor = conn.execute(
        """
        INSERT INTO messages
            (pin_id, to_email, body, sender_id, sender_name, sender_email)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (payload.pin_id, to_email, body, sender_id, sender_name, sender_email),
    )
    message_id = cursor.lastrowid
    conn.commit()

    if payload.pin_id is not None:
        # Other users' messages are for the in-app inbox, not their email.
        # The row is ready for that pass; nothing is emailed to the owner yet.
        print(f"[messages] message {message_id} stored for the pin owner's inbox")
    elif not to_email:
        print(f"[messages] message {message_id} has no recipient")
    else:
        try:
            send_contact(
                to_email, body, pin_title, sender_name, sender_email, sender_id
            )
        except MailError as error:
            # The row is the record; the journal line explains the failure.
            print(f"[messages] could not email message {message_id}: {error}")
        else:
            conn.execute("UPDATE messages SET emailed = 1 WHERE id = ?", (message_id,))
            conn.commit()

    return Ok(message="Your message has been received.")


@router.get("/admin/messages", response_model=list[MessageOut])
def list_messages(_admin: Admin, conn: DB, limit: int = 50) -> list[MessageOut]:
    limit = max(1, min(limit, 200))
    rows = conn.execute(
        """
        SELECT id, pin_id, to_email, body, emailed,
               sender_id, sender_name, sender_email, created_at
          FROM messages ORDER BY id DESC LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [MessageOut(**dict(row)) for row in rows]
