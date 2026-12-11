"""Messages: the map's contact form and in-app conversations between users.

A message without a pin is the contact form; it goes to the map's admin by
email and may be anonymous. A message with a pin must be signed in and starts a
thread for that pin's owner. Replies stay in the same thread and are never
emailed. User-to-user rows keep display names only: no username or email is
exposed to the other person.
"""
from __future__ import annotations

import html
import sqlite3
import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request

from .deps import Admin, CurrentUser, DB, User
from .internal import admin_email as _admin_email
from .internal import admin_user
from .mailer import MailError, send_contact
from .models import (
    InboxPage,
    MessageIn,
    MessageOut,
    Ok,
    ReplyIn,
    ThreadMessage,
    ThreadSummary,
)

router = APIRouter()

MAX_MESSAGE = 2000
THREAD_PREVIEW = 4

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


def _pin_owner(conn: sqlite3.Connection, pin_id: int) -> sqlite3.Row:
    row = conn.execute(
        """
        SELECT p.title, p.private, p.suspended, u.id AS user_id,
               u.name AS owner_name
          FROM pins p JOIN users u ON u.id = p.user_id
         WHERE p.id = ?
        """,
        (pin_id,),
    ).fetchone()
    # A private pin must not become a way to message its owner by guessing ids.
    if row is None or row["private"] or row["suspended"]:
        raise HTTPException(status_code=404, detail="No such pin")
    return row


def _thread_rows(conn: sqlite3.Connection, thread_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT m.id, m.thread_id, m.pin_id, m.sender_id, m.sender_name,
               m.to_user_id, m.body, m.created_at, m.read_at,
               p.title AS pin_title
          FROM messages m
          LEFT JOIN pins p ON p.id = m.pin_id
         WHERE m.thread_id = ?
         ORDER BY m.id
        """,
        (thread_id,),
    ).fetchall()


def _as_timestamp(value: str | None) -> int:
    """SQLite stores UTC without a zone; turn it into Unix milliseconds."""
    try:
        parsed = datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp() * 1000)


def _thread_message(row: sqlite3.Row, user_id: int) -> ThreadMessage:
    sender = html.escape(row["sender_name"] or "")
    body = html.escape(row["body"] or "").replace("\n", "<br>")
    return ThreadMessage(
        id=row["id"],
        meta_html=f"<strong>{sender}</strong>",
        body_html=body,
        created_at=row["created_at"],
        timestamp=_as_timestamp(row["created_at"]),
        mine=row["sender_id"] == user_id,
        read=row["sender_id"] == user_id or row["read_at"] is not None,
    )


def _thread_summary(
    rows: list[sqlite3.Row], user_id: int, preview: int | None = THREAD_PREVIEW
) -> ThreadSummary | None:
    if not rows:
        return None
    other_name = ""
    for row in rows:
        if row["sender_id"] != user_id:
            other_name = row["sender_name"] or ""
            break
    pin_id = next((row["pin_id"] for row in rows if row["pin_id"] is not None), None)
    pin_title = next((row["pin_title"] for row in rows if row["pin_title"]), "")
    shown = rows[-preview:] if preview else rows
    unread = sum(
        1 for row in rows
        if row["to_user_id"] == user_id and row["read_at"] is None
    )
    meta = f"<strong>{html.escape(other_name)}</strong>"
    if pin_title:
        meta += f" — {html.escape(pin_title)}"
    return ThreadSummary(
        thread_id=rows[0]["thread_id"],
        pin_id=pin_id,
        pin_title=pin_title,
        other_name=other_name,
        meta_html=meta,
        preview_html=_thread_message(rows[-1], user_id).body_html,
        messages=[_thread_message(row, user_id) for row in shown],
        total=len(rows),
        has_more=len(shown) < len(rows),
        unread=unread,
    )


def _user_has_thread(
    conn: sqlite3.Connection, thread_id: int, user_id: int
) -> bool:
    return conn.execute(
        "SELECT 1 FROM messages WHERE thread_id = ? AND to_user_id = ? LIMIT 1",
        (thread_id, user_id),
    ).fetchone() is not None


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
        admin = admin_user(conn)
        sender_id = user["id"] if user is not None else None
        sender_name = user["name"] if user is not None else ""
        sender_email = user["email"] if user is not None else ""
        # A signed-in note also lands in the admin's normal Messages inbox, so
        # the admin can answer it in the app. An anonymous note has no account
        # to reply to and stays an emailed contact row.
        to_user_id = (
            admin["id"]
            if user is not None and admin is not None and admin["id"] != user["id"]
            else None
        )
        cursor = conn.execute(
            """
            INSERT INTO messages
                (pin_id, to_user_id, to_email, body, sender_id, sender_name,
                 sender_email)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (None, to_user_id, to_email, body, sender_id, sender_name,
             sender_email),
        )
        message_id = cursor.lastrowid
        if to_user_id is not None:
            conn.execute(
                "UPDATE messages SET thread_id = ? WHERE id = ?",
                (message_id, message_id),
            )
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

    cursor = conn.execute(
        """
        INSERT INTO messages
            (pin_id, to_user_id, to_email, body, sender_id, sender_name,
             sender_email, emailed)
        VALUES (?, ?, '', ?, ?, ?, '', 0)
        """,
        (payload.pin_id, owner["user_id"], body, user["id"], user["name"]),
    )
    message_id = cursor.lastrowid
    conn.execute(
        "UPDATE messages SET thread_id = ? WHERE id = ?", (message_id, message_id)
    )
    conn.commit()
    return Ok(message="Your message has been sent.")


@router.get("/messages", response_model=InboxPage)
def inbox(
    user: User,
    conn: DB,
    limit: int = Query(50, ge=1, le=100),
) -> InboxPage:
    threads = []
    rows = conn.execute(
        """
        SELECT thread_id, max(id) AS last_id
          FROM messages
         WHERE to_user_id = ? AND thread_id IS NOT NULL
         GROUP BY thread_id
         ORDER BY last_id DESC
         LIMIT ?
        """,
        (user["id"], limit),
    ).fetchall()
    for row in rows:
        summary = _thread_summary(
            _thread_rows(conn, row["thread_id"]), user["id"], THREAD_PREVIEW
        )
        if summary is not None:
            threads.append(summary)
    unread = conn.execute(
        "SELECT count(*) FROM messages WHERE to_user_id = ? AND read_at IS NULL",
        (user["id"],),
    ).fetchone()[0]
    return InboxPage(threads=threads, unread=unread)


@router.get("/messages/threads/{thread_id}", response_model=ThreadSummary)
def thread(thread_id: int, user: User, conn: DB) -> ThreadSummary:
    if not _user_has_thread(conn, thread_id, user["id"]):
        raise HTTPException(status_code=404, detail="Thread not found")
    summary = _thread_summary(_thread_rows(conn, thread_id), user["id"], None)
    if summary is None:
        raise HTTPException(status_code=404, detail="Thread not found")
    return summary


@router.post("/messages/threads/{thread_id}/read", response_model=Ok)
def mark_thread_read(thread_id: int, user: User, conn: DB) -> Ok:
    if not _user_has_thread(conn, thread_id, user["id"]):
        raise HTTPException(status_code=404, detail="Thread not found")
    conn.execute(
        "UPDATE messages SET read_at = datetime('now')"
        " WHERE thread_id = ? AND to_user_id = ? AND read_at IS NULL",
        (thread_id, user["id"]),
    )
    conn.commit()
    return Ok(message="Thread marked read.")


@router.post("/messages/threads/{thread_id}/reply", response_model=Ok)
def reply_to_thread(
    thread_id: int,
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
    if not _user_has_thread(conn, thread_id, user["id"]):
        raise HTTPException(status_code=404, detail="Thread not found")

    rows = _thread_rows(conn, thread_id)
    other_id = next(
        (row["sender_id"] for row in rows if row["sender_id"] != user["id"]),
        None,
    )
    if other_id is None:
        other_id = next(
            (row["to_user_id"] for row in rows if row["to_user_id"] != user["id"]),
            None,
        )
    if other_id is None or other_id == user["id"]:
        raise HTTPException(status_code=400, detail="That thread cannot be replied to")
    pin_id = next((row["pin_id"] for row in rows if row["pin_id"] is not None), None)

    conn.execute(
        """
        INSERT INTO messages
            (pin_id, thread_id, to_user_id, to_email, body, sender_id,
             sender_name, sender_email, emailed)
        VALUES (?, ?, ?, '', ?, ?, ?, '', 0)
        """,
        (pin_id, thread_id, other_id, body, user["id"], user["name"]),
    )
    conn.execute(
        "UPDATE messages SET read_at = COALESCE(read_at, datetime('now'))"
        " WHERE thread_id = ? AND to_user_id = ?",
        (thread_id, user["id"]),
    )
    conn.commit()
    return Ok(message="Your reply has been sent.")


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
        SELECT id, pin_id, sender_id, thread_id
          FROM messages
         WHERE id = ? AND to_user_id = ?
        """,
        (message_id, user["id"]),
    ).fetchone()
    if original is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if original["sender_id"] is None or original["sender_id"] == user["id"]:
        raise HTTPException(status_code=400, detail="That message cannot be replied to")

    thread_id = original["thread_id"] or original["id"]
    conn.execute(
        """
        INSERT INTO messages
            (pin_id, thread_id, to_user_id, to_email, body, sender_id,
             sender_name, sender_email, emailed)
        VALUES (?, ?, ?, '', ?, ?, ?, '', 0)
        """,
        (
            original["pin_id"],
            thread_id,
            original["sender_id"],
            body,
            user["id"],
            user["name"],
        ),
    )
    conn.execute(
        "UPDATE messages SET read_at = COALESCE(read_at, datetime('now')),"
        " thread_id = ? WHERE id = ?",
        (thread_id, message_id),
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
