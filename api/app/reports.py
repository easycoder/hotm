"""Complaints about pins: the report form, admin viewer and decisions.

A report is separate from the messaging inbox, but every decision also sends a
normal internal message to the reporter (and, when a pin is made private, to
its owner). The report row keeps a title snapshot so the viewer still makes
sense if the pin is later deleted.
"""
from __future__ import annotations

import html
import time
from datetime import date

from fastapi import APIRouter, HTTPException, Query, Request

from .deps import Admin, DB, User
from .internal import admin_email, send_internal
from .mailer import MailError, send_report
from .models import Ok, ReportActionIn, ReportIn, ReportOut

router = APIRouter()

MAX_REASON = 2000
_attempts: dict[str, list[float]] = {}


def _allow(request: Request, scope: str, limit: int, window: int) -> None:
    key = f"{scope}:{request.client.host if request.client else 'unknown'}"
    now = time.time()
    bucket = [stamp for stamp in _attempts.get(key, []) if now - stamp < window]
    if len(bucket) >= limit:
        raise HTTPException(
            status_code=429,
            detail="Too many reports; please wait a few minutes",
        )
    bucket.append(now)
    _attempts[key] = bucket


def _day(value: str, name: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise HTTPException(
            status_code=400, detail=f"{name} must be a date like 2026-12-11"
        ) from error


def _report(row) -> ReportOut:
    reporter = html.escape(row["reporter_name"] or "")
    title = html.escape(row["pin_title"] or "")
    reason = html.escape(row["reason"] or "").replace("\n", "<br>")
    meta = f"<strong>{title or 'pin'}</strong> — {reporter or 'reader'}"
    if row["owner_name"]:
        meta += f"<br>Owner: {html.escape(row['owner_name'])}"
    return ReportOut(
        id=row["id"],
        pin_id=row["pin_id"],
        pin_title=row["pin_title"] or "",
        owner_id=row["owner_id"],
        owner_name=row["owner_name"] or "",
        reporter_id=row["reporter_id"],
        reporter_name=row["reporter_name"] or "",
        reason_html=reason,
        meta_html=meta,
        status=row["status"],
        pin_private=bool(row["pin_private"]) if row["pin_private"] is not None else False,
        pin_suspended=(
            bool(row["pin_suspended"]) if row["pin_suspended"] is not None else False
        ),
        pin_was_suspended=bool(row["pin_was_suspended"]),
        created_at=row["created_at"],
        resolved_at=row["resolved_at"],
    )


@router.post("/reports", response_model=Ok)
def create_report(
    payload: ReportIn, request: Request, conn: DB, user: User
) -> Ok:
    _allow(request, "report", limit=5, window=600)
    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(status_code=400, detail="Say what the problem is.")
    if len(reason) > MAX_REASON:
        raise HTTPException(
            status_code=400,
            detail=f"The report must be under {MAX_REASON} characters.",
        )

    pin = conn.execute(
        "SELECT id, title, private, suspended, user_id FROM pins WHERE id = ?",
        (payload.pin_id,),
    ).fetchone()
    if pin is None or pin["private"] or pin["suspended"]:
        raise HTTPException(status_code=404, detail="No such pin")
    if pin["user_id"] == user["id"]:
        raise HTTPException(status_code=400, detail="You cannot report your own pin")
    duplicate = conn.execute(
        """
        SELECT 1 FROM reports
         WHERE pin_id = ? AND reporter_id = ?
           AND status IN ('open', 'pending')
         LIMIT 1
        """,
        (pin["id"], user["id"]),
    ).fetchone()
    if duplicate is not None:
        raise HTTPException(
            status_code=400, detail="You have already reported this pin"
        )

    cursor = conn.execute(
        """
        INSERT INTO reports
            (pin_id, pin_title, owner_id, reporter_id, reason,
             status, pin_was_suspended)
        VALUES (?, ?, ?, ?, ?, 'open', ?)
        """,
        (
            pin["id"], pin["title"], pin["user_id"], user["id"],
            reason, 1 if pin["suspended"] else 0,
        ),
    )
    report_id = cursor.lastrowid
    conn.commit()

    to_email = admin_email(conn)
    if not to_email:
        print(f"[reports] report {report_id} has no admin email")
    else:
        try:
            send_report(
                to_email,
                pin["title"],
                reason,
                user["name"],
                user["email"],
                user["id"],
                pin["id"],
            )
        except MailError as error:
            print(f"[reports] could not email report {report_id}: {error}")
    return Ok(message="Your report has been received.")


@router.get("/reports", response_model=list[ReportOut])
def list_reports(
    _admin: Admin,
    conn: DB,
    start: str = Query("", max_length=10),
    end: str = Query("", max_length=10),
) -> list[ReportOut]:
    if start:
        start = _day(start, "start")
    if end:
        end = _day(end, "end")
    if start and end and start > end:
        raise HTTPException(status_code=400, detail="The date range is backwards")

    clauses = []
    values: list[str] = []
    if start:
        clauses.append("date(r.created_at) >= ?")
        values.append(start)
    if end:
        clauses.append("date(r.created_at) <= ?")
        values.append(end)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = conn.execute(
        f"""
        SELECT r.id, r.pin_id, r.pin_title, r.owner_id, r.reporter_id,
               r.reason, r.status, r.pin_was_suspended, r.created_at,
               r.resolved_at, p.private AS pin_private,
               p.suspended AS pin_suspended,
               reporter.name AS reporter_name, owner.name AS owner_name
          FROM reports r
          LEFT JOIN pins p ON p.id = r.pin_id
          LEFT JOIN users reporter ON reporter.id = r.reporter_id
          LEFT JOIN users owner ON owner.id = r.owner_id
          {where}
         ORDER BY r.id DESC
         LIMIT 100
        """,
        values,
    ).fetchall()
    return [_report(row) for row in rows]


@router.post("/reports/{report_id}/action", response_model=Ok)
def act_on_report(
    report_id: int,
    payload: ReportActionIn,
    conn: DB,
    admin: Admin,
) -> Ok:
    action = payload.action.strip().lower()
    if action not in ("pending", "upheld", "dismiss"):
        raise HTTPException(status_code=400, detail="Unknown report action")
    row = conn.execute(
        """
        SELECT r.id, r.pin_id, r.pin_title, r.owner_id, r.reporter_id,
               r.status, r.pin_was_suspended,
               p.private AS pin_private, p.suspended AS pin_suspended,
               p.user_id AS current_owner
          FROM reports r
          LEFT JOIN pins p ON p.id = r.pin_id
         WHERE r.id = ?
        """,
        (report_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Report not found")
    if row["status"] in ("upheld", "dismissed"):
        raise HTTPException(status_code=400, detail="That report is already resolved")
    if row["pin_id"] is None:
        raise HTTPException(status_code=400, detail="The pin no longer exists")

    if action == "dismiss":
        other_active = conn.execute(
            """
            SELECT 1 FROM reports
             WHERE pin_id = ? AND id <> ?
               AND status IN ('pending', 'upheld')
             LIMIT 1
            """,
            (row["pin_id"], report_id),
        ).fetchone()
        new_suspended = (
            True if other_active is not None else bool(row["pin_was_suspended"])
        )
        status = "dismissed"
    else:
        new_suspended = True
        status = "upheld" if action == "upheld" else "pending"

    conn.execute(
        "UPDATE pins SET suspended = ?, updated_at = datetime('now') WHERE id = ?",
        (1 if new_suspended else 0, row["pin_id"]),
    )
    conn.execute(
        """
        UPDATE reports
           SET status = ?, resolved_at = datetime('now'), admin_id = ?
         WHERE id = ?
        """,
        (status, admin["id"], report_id),
    )

    title = row["pin_title"] or "your pin"
    reporter_body = {
        "pending": (
            f'Your report about "{title}" is being investigated. '
            "The pin has been suspended (hidden) for now."
        ),
        "upheld": (
            f'Your report about "{title}" has been upheld. '
            "The pin has been suspended (hidden)."
        ),
        "dismiss": (
            f'Your report about "{title}" has been dismissed. '
            "The pin will remain public."
        ),
    }[action]
    send_internal(
        conn, admin["id"], admin["name"], row["reporter_id"], row["pin_id"],
        reporter_body,
    )

    owner_id = row["owner_id"] or row["current_owner"]
    if new_suspended and owner_id:
        owner_body = (
            f'Your pin "{title}" has been suspended (hidden) while a complaint '
            "is investigated."
            if action == "pending"
            else f'A complaint about your pin "{title}" has been upheld. '
            "The pin is now suspended (hidden)."
        )
        send_internal(
            conn, admin["id"], admin["name"], owner_id, row["pin_id"], owner_body
        )
    elif (
        action == "dismiss"
        and row["pin_suspended"]
        and not new_suspended
        and owner_id
    ):
        send_internal(
            conn, admin["id"], admin["name"], owner_id, row["pin_id"],
            f'The complaint about your pin "{title}" has been dismissed. '
            "The pin is visible again.",
        )
    conn.commit()
    return Ok(message="The report has been updated.")
