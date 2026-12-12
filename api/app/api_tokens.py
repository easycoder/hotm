"""Personal access tokens for the machine-to-machine write API.

These are deliberately separate from the one-use `tokens` table used for email
verification and password reset. A PAT belongs to one signed-in account, is
shown once, and is stored only as a hash. Only the fixed `pins:write` scope is
issued for now; admin scopes are never available through this route.
"""
from __future__ import annotations

import secrets
import sqlite3
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request

from . import security
from .config import settings
from .deps import DB, User
from .models import ApiTokenCreateIn, ApiTokenCreatedOut, ApiTokenOut, Ok

router = APIRouter()

SCOPE = "pins:write"
MAX_TOKENS = 20


def _scopes(value: str) -> list[str]:
    return [scope.strip() for scope in (value or "").split(",") if scope.strip()]


def _out(row: sqlite3.Row) -> ApiTokenOut:
    return ApiTokenOut(
        id=row["id"],
        name=row["name"],
        prefix=row["prefix"],
        scopes=_scopes(row["scopes"]),
        created_at=row["created_at"],
        last_used_at=row["last_used_at"],
        expires_at=row["expires_at"],
        revoked=bool(row["revoked_at"]),
    )


def _origin_ok(request: Request) -> None:
    """Reject a browser write from an origin the UI does not own."""
    origin = request.headers.get("origin") or ""
    if origin:
        if origin not in settings.ui_origins:
            raise HTTPException(status_code=403, detail="Origin not allowed")
        return
    if (request.headers.get("sec-fetch-site") or "").lower() == "cross-site":
        raise HTTPException(status_code=403, detail="Origin not allowed")


def _clean_name(value: str) -> str:
    name = (value or "").strip()
    if not name or len(name) > 80:
        raise HTTPException(
            status_code=400, detail="A token name of up to 80 characters is required"
        )
    if any(character in name for character in "<>&"):
        raise HTTPException(status_code=400, detail="The token name contains unsupported characters")
    return name


@router.get("", response_model=list[ApiTokenOut])
def list_tokens(
    user: User,
    conn: DB,
    include_revoked: bool = False,
) -> list[ApiTokenOut]:
    """List active tokens by default; revoked/expired rows are audit history.

    The Account dialog should not grow a museum of every token ever revoked,
    so the normal list hides them. Passing `include_revoked=true` exposes the
    retained rows for an audit without deleting the history.
    """
    if include_revoked:
        rows = conn.execute(
            "SELECT * FROM api_tokens WHERE user_id = ?"
            " ORDER BY created_at DESC, id DESC",
            (user["id"],),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM api_tokens
             WHERE user_id = ?
               AND revoked_at IS NULL
               AND (expires_at IS NULL OR datetime(expires_at) > datetime('now'))
             ORDER BY created_at DESC, id DESC
            """,
            (user["id"],),
        ).fetchall()
    return [_out(row) for row in rows]


@router.post("", response_model=ApiTokenCreatedOut, status_code=201)
def create_token(
    payload: ApiTokenCreateIn,
    request: Request,
    user: User,
    conn: DB,
) -> ApiTokenCreatedOut:
    _origin_ok(request)
    if not user["email_verified"]:
        raise HTTPException(status_code=403, detail="Verify the account email first")
    name = _clean_name(payload.name)
    active = conn.execute(
        """
        SELECT count(*) FROM api_tokens
         WHERE user_id = ? AND revoked_at IS NULL
           AND (expires_at IS NULL OR datetime(expires_at) > datetime('now'))
        """,
        (user["id"],),
    ).fetchone()[0]
    if active >= MAX_TOKENS:
        raise HTTPException(status_code=429, detail="Revoke an older token first")

    days = payload.expires_in_days
    if days is None:
        days = settings.api_token_days
    if days < 1 or days > max(1, settings.api_token_days):
        raise HTTPException(
            status_code=400,
            detail=f"Token lifetime must be between 1 and {max(1, settings.api_token_days)} days",
        )

    prefix = secrets.token_hex(4)
    secret = secrets.token_urlsafe(32)
    token = f"hotm_{prefix}_{secret}"
    expires_at = security.later(timedelta(days=days))
    cursor = conn.execute(
        """
        INSERT INTO api_tokens (user_id, name, prefix, token_hash, scopes, expires_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user["id"], name, prefix, security.token_hash(token), SCOPE, expires_at),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM api_tokens WHERE id = ?", (cursor.lastrowid,)).fetchone()
    data = _out(row).model_dump()
    data["token"] = token
    return ApiTokenCreatedOut(**data)


@router.post("/{token_id}/revoke", response_model=Ok)
def revoke_token(token_id: int, request: Request, user: User, conn: DB) -> Ok:
    _origin_ok(request)
    row = conn.execute(
        "SELECT * FROM api_tokens WHERE id = ? AND user_id = ?",
        (token_id, user["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Token not found")
    conn.execute(
        "UPDATE api_tokens SET revoked_at = datetime('now') WHERE id = ?",
        (token_id,),
    )
    conn.commit()
    return Ok(message="Token revoked")
