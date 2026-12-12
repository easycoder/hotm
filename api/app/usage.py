"""Traffic totals and the translation-budget guard.

Requests are counted per day, route group and status, without IP addresses or
user agents — enough to see traffic growing, and nothing that needs consent.
Translation use is counted per month against the free-tier allowance; when it
passes 50%, 80% or 100% the admin is emailed once for each threshold.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from . import db
from .config import settings
from .mailer import MailError, send_mail

THRESHOLDS = (0.50, 0.80, 1.00)


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def this_month() -> str:
    return today()[:7]


def route_group(path: str) -> str:
    """A stable label for the traffic table, not the raw path."""
    if path.startswith("/media/"):
        return "/media"
    if path.startswith("/public/pins/"):
        return "/public/pins/{id}"
    if path.startswith("/pins/"):
        parts = path.strip("/").split("/")
        if len(parts) >= 2 and parts[1].isdigit():
            suffix = f"/{parts[2]}" if len(parts) > 2 else ""
            return f"/pins/{{id}}{suffix}"
        return "/pins"
    if path.startswith("/auth/"):
        return path
    return path


def record_request(path: str, status: int, nbytes: int) -> None:
    conn = db.connect()
    try:
        conn.execute(
            """
            INSERT INTO traffic (day, route, status, count, bytes)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT (day, route, status) DO UPDATE SET
                count = count + 1,
                bytes = bytes + excluded.bytes
            """,
            (today(), route_group(path), status, max(0, nbytes)),
        )
        conn.commit()
    finally:
        conn.close()


def add_usage(kind: str, amount: int) -> None:
    conn = db.connect()
    try:
        conn.execute(
            """
            INSERT INTO usage (month, kind, amount) VALUES (?, ?, ?)
            ON CONFLICT (month, kind) DO UPDATE SET amount = amount + excluded.amount
            """,
            (this_month(), kind, max(0, amount)),
        )
        conn.commit()
        check_translation_budget(conn)
    finally:
        conn.close()


def record_translation(characters: int) -> None:
    """Call this from the translation path when it is added."""
    add_usage("translation_chars", characters)


def _admin_email(conn: sqlite3.Connection) -> str:
    if settings.admin_alert_email:
        return settings.admin_alert_email
    row = conn.execute(
        "SELECT email FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1"
    ).fetchone()
    return row["email"] if row else ""


def _alert(conn: sqlite3.Connection, key: str, subject: str, body: str) -> None:
    if conn.execute("SELECT 1 FROM alerts WHERE key = ?", (key,)).fetchone():
        return
    recipient = _admin_email(conn)
    if not recipient:
        print(f"[usage] {subject}\n{body}")
        conn.execute(
            "INSERT INTO alerts (key, sent_at) VALUES (?, ?)",
            (key, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        conn.commit()
        return
    try:
        send_mail(recipient, subject, body)
    except MailError as error:
        # Leave the alert unrecorded so the next attempt can retry.
        print(f"[usage] could not send alert to {recipient}: {error}")
        return
    conn.execute(
        "INSERT INTO alerts (key, sent_at) VALUES (?, ?)",
        (key, datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    conn.commit()


def check_translation_budget(conn: sqlite3.Connection) -> None:
    budget = settings.translate_free_chars
    if budget <= 0:
        return
    row = conn.execute(
        "SELECT amount FROM usage WHERE month = ? AND kind = 'translation_chars'",
        (this_month(),),
    ).fetchone()
    amount = row["amount"] if row else 0
    if amount <= 0:
        return
    fraction = amount / budget
    for threshold in THRESHOLDS:
        if fraction < threshold:
            continue
        percent = int(threshold * 100)
        key = f"translation:{this_month()}:{percent}"
        subject = f"HOTM translation use at {percent}% of the free tier"
        body = (
            f"Translation use for {this_month()} has reached {amount:,} characters, "
            f"{fraction:.0%} of the {budget:,}-character allowance.\n\n"
            "At 100% the provider starts charging. Check the plan and your budget "
            "before the next request in a new language.\n"
        )
        _alert(conn, key, subject, body)


def report(conn: sqlite3.Connection) -> dict:
    day = today()
    month = this_month()
    today_rows = conn.execute(
        "SELECT route, status, count, bytes FROM traffic WHERE day = ?"
        " ORDER BY count DESC",
        (day,),
    ).fetchall()
    month_totals = conn.execute(
        "SELECT coalesce(sum(count), 0) AS requests, coalesce(sum(bytes), 0) AS bytes"
        " FROM traffic WHERE day LIKE ?",
        (month + "-%",),
    ).fetchone()
    since = (datetime.now(timezone.utc).date() - timedelta(days=29)).isoformat()
    daily = conn.execute(
        "SELECT day, sum(count) AS requests, sum(bytes) AS bytes FROM traffic"
        " WHERE day >= ? GROUP BY day ORDER BY day",
        (since,),
    ).fetchall()
    used = conn.execute(
        "SELECT amount FROM usage WHERE month = ? AND kind = 'translation_chars'",
        (month,),
    ).fetchone()
    amount = used["amount"] if used else 0
    return {
        "today": {
            "day": day,
            "requests": sum(row["count"] for row in today_rows),
            "bytes": sum(row["bytes"] for row in today_rows),
            "routes": [dict(row) for row in today_rows],
        },
        "month": {"month": month, **dict(month_totals)},
        "daily": [dict(row) for row in daily],
        "translation": {
            "month": month,
            "characters": amount,
            "free_tier": settings.translate_free_chars,
            "fraction": round(amount / settings.translate_free_chars, 4)
            if settings.translate_free_chars
            else 0,
        },
    }
