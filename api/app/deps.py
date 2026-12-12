"""Shared request dependencies: the database connection and the session user."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Annotated, Generator

from fastapi import Depends, HTTPException, Request

from . import db, security


def get_db() -> Generator[sqlite3.Connection, None, None]:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


DB = Annotated[sqlite3.Connection, Depends(get_db)]


def current_user(request: Request, conn: DB) -> sqlite3.Row | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    row = conn.execute(
        "SELECT id, email, name, username, email_verified, is_admin, lang"
        " FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        request.session.clear()
        return None
    return row


CurrentUser = Annotated[sqlite3.Row | None, Depends(current_user)]


def require_user(user: CurrentUser) -> sqlite3.Row:
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user


User = Annotated[sqlite3.Row, Depends(require_user)]


def require_admin(user: CurrentUser) -> sqlite3.Row:
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Admin only")
    return user


Admin = Annotated[sqlite3.Row, Depends(require_admin)]


@dataclass(frozen=True)
class ApiPrincipal:
    """A machine caller: the token's owner plus the token's scopes."""

    user: sqlite3.Row
    token_id: int
    token_name: str
    scopes: frozenset[str]


def _scopes(value: str) -> frozenset[str]:
    return frozenset(scope.strip() for scope in (value or "").split(",") if scope.strip())


def api_principal(request: Request, conn: DB) -> ApiPrincipal:
    """Resolve a Bearer PAT, never a session cookie.

    `/v1` is deliberately token-only. Letting it fall back to the cookie would
    bring CSRF back into the write API and blur which principal is acting.
    """
    header = request.headers.get("authorization") or ""
    scheme, _, raw = header.partition(" ")
    if scheme.lower() != "bearer" or not raw.strip():
        raise HTTPException(status_code=401, detail="A Bearer token is required")
    token = raw.strip()
    if not token.startswith("hotm_"):
        raise HTTPException(status_code=401, detail="Invalid token")
    row = conn.execute(
        """
        SELECT * FROM api_tokens
         WHERE token_hash = ?
           AND revoked_at IS NULL
           AND (expires_at IS NULL OR datetime(expires_at) > datetime('now'))
        """,
        (security.token_hash(token),),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = conn.execute(
        "SELECT id, email, name, username, email_verified, is_admin, lang"
        " FROM users WHERE id = ?",
        (row["user_id"],),
    ).fetchone()
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    if not user["email_verified"]:
        raise HTTPException(status_code=403, detail="Verify the account email first")

    # A write for every request would turn reads of the API into hot rows.
    # One update a minute is enough for a "last used" display.
    conn.execute(
        """
        UPDATE api_tokens
           SET last_used_at = datetime('now')
         WHERE id = ?
           AND (last_used_at IS NULL OR datetime(last_used_at) < datetime('now', '-1 minute'))
        """,
        (row["id"],),
    )
    conn.commit()
    return ApiPrincipal(
        user=user,
        token_id=row["id"],
        token_name=row["name"],
        scopes=_scopes(row["scopes"]),
    )


ApiPrincipalDep = Annotated[ApiPrincipal, Depends(api_principal)]


def require_scope(scope: str):
    def dependency(principal: ApiPrincipalDep) -> ApiPrincipal:
        if scope not in principal.scopes:
            raise HTTPException(status_code=403, detail=f"Missing scope: {scope}")
        return principal

    return dependency


PinsWriter = Annotated[ApiPrincipal, Depends(require_scope("pins:write"))]
