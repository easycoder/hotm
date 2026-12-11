"""Shared request dependencies: the database connection and the session user."""
from __future__ import annotations

import sqlite3
from typing import Annotated, Generator

from fastapi import Depends, HTTPException, Request

from . import db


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
