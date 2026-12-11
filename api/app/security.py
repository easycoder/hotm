"""Passwords, tokens and the small validation rules the auth routes share."""
from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_hasher = PasswordHasher()
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[a-z0-9_][a-z0-9_-]{2,23}$")

VERIFY_TTL = timedelta(hours=24)
RESET_TTL = timedelta(hours=1)
EMAIL_CHANGE_TTL = timedelta(hours=24)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def later(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) + delta).isoformat(timespec="seconds")


def normalise_email(value: str) -> str:
    return value.strip().lower()


def valid_email(value: str) -> bool:
    return bool(EMAIL_RE.match(value)) and len(value) <= 254


def valid_password(value: str) -> bool:
    return isinstance(value, str) and 8 <= len(value) <= 200


def normalise_username(value: str | None) -> str:
    return (value or "").strip().lower()


def valid_username(value: str) -> bool:
    return bool(USERNAME_RE.match(value))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_token(
    conn: sqlite3.Connection, user_id: int, kind: str, ttl: timedelta
) -> str:
    """Return a fresh token and store only its hash.

    Any earlier unused token of the same kind is replaced, so a second
    "resend" makes the previous link stop working.
    """
    token = secrets.token_urlsafe(32)
    conn.execute(
        "DELETE FROM tokens WHERE user_id = ? AND kind = ? AND used_at IS NULL",
        (user_id, kind),
    )
    conn.execute(
        "INSERT INTO tokens (user_id, kind, token_hash, expires_at) VALUES (?, ?, ?, ?)",
        (user_id, kind, token_hash(token), later(ttl)),
    )
    return token


def consume_token(conn: sqlite3.Connection, kind: str, token: str) -> int | None:
    """Mark a token used and return its user id, or None when it is not valid."""
    row = conn.execute(
        """
        SELECT id, user_id, expires_at
          FROM tokens
         WHERE token_hash = ? AND kind = ? AND used_at IS NULL
        """,
        (token_hash(token), kind),
    ).fetchone()
    if row is None:
        return None
    if row["expires_at"] < now():
        return None
    conn.execute("UPDATE tokens SET used_at = ? WHERE id = ?", (now(), row["id"]))
    return row["user_id"]


def create_email_change(
    conn: sqlite3.Connection,
    user_id: int,
    new_email: str,
    ttl: timedelta = EMAIL_CHANGE_TTL,
) -> str:
    """Return a fresh email-change token and store only its hash.

    A new request replaces any earlier unused one, so only the most recent
    confirmation link works.
    """
    token = secrets.token_urlsafe(32)
    conn.execute(
        "DELETE FROM email_changes WHERE user_id = ? AND used_at IS NULL",
        (user_id,),
    )
    conn.execute(
        "INSERT INTO email_changes (user_id, new_email, token_hash, expires_at)"
        " VALUES (?, ?, ?, ?)",
        (user_id, new_email, token_hash(token), later(ttl)),
    )
    return token


def consume_email_change(conn: sqlite3.Connection, token: str) -> sqlite3.Row | None:
    """Mark an email-change token used and return its row, or None if invalid."""
    row = conn.execute(
        """
        SELECT id, user_id, new_email, expires_at
          FROM email_changes
         WHERE token_hash = ? AND used_at IS NULL
        """,
        (token_hash(token),),
    ).fetchone()
    if row is None:
        return None
    if row["expires_at"] < now():
        return None
    conn.execute("UPDATE email_changes SET used_at = ? WHERE id = ?", (now(), row["id"]))
    return row
