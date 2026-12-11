"""Admin lookup and the small internal-message helper shared by messages/reports.

User-to-user notes are never emailed. A note starts its own thread; replies
join that thread through the normal messaging API.
"""
from __future__ import annotations

import sqlite3

from .config import settings


def admin_user(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id, email, name, username, email_verified, is_admin, lang"
        " FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1"
    ).fetchone()


def admin_email(conn: sqlite3.Connection) -> str:
    if settings.admin_alert_email:
        return settings.admin_alert_email
    row = admin_user(conn)
    return row["email"] if row else ""


def send_internal(
    conn: sqlite3.Connection,
    sender_id: int,
    sender_name: str,
    to_user_id: int,
    pin_id: int | None,
    body: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO messages
            (pin_id, to_user_id, to_email, body, sender_id, sender_name,
             sender_email, emailed)
        VALUES (?, ?, '', ?, ?, ?, '', 0)
        """,
        (pin_id, to_user_id, body, sender_id, sender_name),
    )
    message_id = cursor.lastrowid
    conn.execute(
        "UPDATE messages SET thread_id = ? WHERE id = ?", (message_id, message_id)
    )
    return message_id
