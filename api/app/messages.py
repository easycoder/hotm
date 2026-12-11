"""Messages: the map's contact form and in-app messages between users.

A message without a pin is the contact form; it goes to the map's admin by
email and may be anonymous. A message with a pin must be signed in and is
stored for that pin's owner, never emailed. User-to-user rows keep a display
name snapshot only: no username or email is exposed to the recipient.
"""
from __future__ import annotations

import html
import sqlite3
import time

from fastapi import APIRouter, HTTPException, Query, Request

from .config import settings
from .deps import Admin, CurrentUser, DB, User
from .mailer import MailError, send_contact
from .models import InboxMessage, InboxPage, MessageIn, MessageOut, Ok, ReplyIn

router = APIRouter()

MAX_MESSAGE = 2000

_attempts: dict[str, list[float]] = {}


def _allow(request: Request, scope: str, limit: int, window: int) -> None:
    key = f"{scope}:{request.client.host if request.client else 'unknown'}"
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
        SELECT p.title, p.private, u.id AS user_id, u.name AS owner_name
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
    body = payload.message.strip()
    if not body:
        raise HTTPException(status_code=400, detail="Write a message before sending.")
    if len(body) > MAX_MESSAGE:
        raise HTTPException(
            status_code=400,
            detail=f"The message must be under {MAX_MESSAGE} characters.",
        )

    if payload.pin_id is None:
        _allow(request, "contact", limit=3, window=600)
        to_email = _admin_email(conn)
        sender_id = user["id"] if user is not None else None
        sender_name = user["name"] if user is not None else ""
        sender_email = user["email"] if user is not None else ""
        cursor = conn.execute(
            """
            INSERT INTO messages
                (pin_id, to_email, body, sender_id, sender_name, sender_email)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (None, to_email, body, sender_id, sender_name, sender_email),
        )
        message_id = cursor.lastrowid
        conn.commit()

        if not to_email:
            print(f"[messages] message {message_id} has no recipient")
        else:
            try:
                send_contact(
                    to_email, body, "", sender_name, sender_email, sender_id
                )
            except MailError as error:
                # The row is the record; the journal line explains the failure.
                print(f"[messages] could not email message {message_id}: {error}")
            else:
                conn.execute(
                    "UPDATE messages SET emailed = 1 WHERE id = ?", (message_id,)
                )
                conn.commit()
        return Ok(message="Your message has been received.")

    _allow(request, "pin", limit=20, window=600)
    if user is None:
        raise HTTPException(
            status_code=401, detail="Sign in to message the pin's owner"
        )
    owner = _pin_owner(conn, payload.pin_id)
    if owner["user_id"] == user["id"]:
        raise HTTPException(status_code=400, detail="That is your own pin")

    conn.execute(
        """
        INSERT INTO messages
            (pin_id, to_user_id, to_email, body, sender_id, sender_name,
             sender_email, emailed)
        VALUES (?, ?, '', ?, ?, ?, '', 0)
        """,
        (payload.pin_id, owner["user_id"], body, user["id"], user["name"]),
    )
    conn.commit()
    return Ok(message="Your message has been sent.")


@router.get("/messages", response_model=InboxPage)
def inbox(
    user: User,
    conn: DB,
    limit: int = Query(50, ge=1, le=100),
) -> InboxPage:
    rows = conn.execute(
        """
        SELECT m.id, m.pin_id, m.sender_name, m.body, m.created_at,
               m.read_at, p.title AS pin_title
          FROM messages m
          LEFT JOIN pins p ON p.id = m.pin_id
         WHERE m.to_user_id = ?
         ORDER BY m.id DESC
         LIMIT ?
        """,
        (user["id"], limit),
    ).fetchall()
    unread = conn.execute(
        "SELECT count(*) FROM messages WHERE to_user_id = ? AND read_at IS NULL",
        (user["id"],),
    ).fetchone()[0]

    messages = []
    for row in rows:
        sender = html.escape(row["sender_name"] or "")
        meta = f"<strong>{sender}</strong>"
        if row["pin_title"]:
            meta += f" — {html.escape(row['pin_title'])}"
        body = html.escape(row["body"] or "").replace("\n", "<br>")
        messages.append(
            InboxMessage(
                id=row["id"],
                pin_id=row["pin_id"],
                sender_name=row["sender_name"] or "",
                meta_html=meta,
                body_html=body,
                created_at=row["created_at"],
                read=row["read_at"] is not None,
            )
        )
    return InboxPage(messages=messages, unread=unread)


@router.post("/messages/{message_id}/reply", response_model=Ok)
def reply(
    message_id: int,
    payload: ReplyIn,
    request: Request,
    conn: DB,
    user: User,
) -> Ok:
    _allow(request, "reply", limit=20, window=600)
    body = payload.message.strip()
    if not body:
        raise HTTPException(status_code=400, detail="Write a reply before sending.")
    if len(body) > MAX_MESSAGE:
        raise HTTPException(
            status_code=400,
            detail=f"The message must be under {MAX_MESSAGE} characters.",
        )

    original = conn.execute(
        """
        SELECT id, pin_id, sender_id
          FROM messages
         WHERE id = ? AND to_user_id = ?
        """,
        (message_id, user["id"]),
    ).fetchone()
    if original is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if original["sender_id"] is None or original["sender_id"] == user["id"]:
        raise HTTPException(status_code=400, detail="That message cannot be replied to")

    conn.execute(
        """
        INSERT INTO messages
            (pin_id, to_user_id, to_email, body, sender_id, sender_name,
             sender_email, emailed)
        VALUES (?, ?, '', ?, ?, ?, '', 0)
        """,
        (
            original["pin_id"],
            original["sender_id"],
            body,
            user["id"],
            user["name"],
        ),
    )
    conn.execute(
        "UPDATE messages SET read_at = COALESCE(read_at, datetime('now'))"
        " WHERE id = ?",
        (message_id,),
    )
    conn.commit()
    return Ok(message="Your reply has been sent.")


@router.post("/messages/read", response_model=Ok)
def mark_read(user: User, conn: DB) -> Ok:
    conn.execute(
        "UPDATE messages SET read_at = datetime('now')"
        " WHERE to_user_id = ? AND read_at IS NULL",
        (user["id"],),
    )
    conn.commit()
    return Ok(message="Messages marked read.")


@router.get("/admin/messages", response_model=list[MessageOut])
def list_messages(_admin: Admin, conn: DB, limit: int = 50) -> list[MessageOut]:
    limit = max(1, min(limit, 200))
    rows = conn.execute(
        """
        SELECT id, pin_id, to_email, body, emailed,
               sender_id, sender_name, sender_email, created_at
          FROM messages
         WHERE to_user_id IS NULL
         ORDER BY id DESC LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [MessageOut(**dict(row)) for row in rows]
