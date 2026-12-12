"""Accounts: registration, verification, login, logout, reset.

The browser runtime's `rest` family can only GET and POST, so every write here
is a POST. The session is Starlette's signed cookie; no bearer token is needed.
"""
from __future__ import annotations

import sqlite3
import time
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request

from . import security, storage
from .config import settings
from .deps import DB, CurrentUser, User
from .mailer import (
    MailError,
    send_email_change,
    send_email_changed,
    send_reset,
    send_verification,
)
from .models import (
    EmailChangeIn,
    ImageUsage,
    EmailIn,
    LangIn,
    LoginIn,
    NameChangeIn,
    Ok,
    PasswordChangeIn,
    RegisterIn,
    ResetIn,
    TokenIn,
    UsernameChangeIn,
    UserOut,
)

router = APIRouter()

# A small in-process guard against mail-bombing the endpoints. One uvicorn
# worker serves this app; a multi-worker deployment would need a shared store.
_attempts: dict[str, list[float]] = {}


def _allow(request: Request, scope: str, limit: int = 8, window: int = 60) -> None:
    key = f"{scope}:{request.client.host if request.client else 'unknown'}"
    now = time.time()
    bucket = [stamp for stamp in _attempts.get(key, []) if now - stamp < window]
    if len(bucket) >= limit:
        raise HTTPException(status_code=429, detail="Too many attempts; wait a minute")
    bucket.append(now)
    _attempts[key] = bucket


def _out(row: sqlite3.Row) -> UserOut:
    return UserOut(
        id=row["id"],
        email=row["email"],
        name=row["name"],
        username=row["username"],
        email_verified=bool(row["email_verified"]),
        lang=row["lang"],
        is_admin=bool(row["is_admin"]),
    )


def _lang(value: str | None) -> str:
    lang = (value or "en").strip().lower()[:16]
    return lang or "en"


def _user_by_email(conn: sqlite3.Connection, email: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def _full_user(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


@router.post("/register", response_model=Ok)
def register(
    payload: RegisterIn,
    request: Request,
    conn: DB,
) -> Ok:
    _allow(request, "register", limit=5, window=300)

    email = security.normalise_email(payload.email)
    name = payload.name.strip()
    username = security.normalise_username(payload.username)
    if not security.valid_email(email):
        raise HTTPException(status_code=400, detail="A valid email address is required")
    if not name or len(name) > 80:
        raise HTTPException(status_code=400, detail="A name of up to 80 characters is required")
    if any(character in name for character in "<>&"):
        raise HTTPException(status_code=400, detail="The name contains unsupported characters")
    if not security.valid_username(username):
        raise HTTPException(
            status_code=400,
            detail="A username of 3 to 24 letters, numbers, _ or - is required",
        )
    if not security.valid_password(payload.password):
        raise HTTPException(
            status_code=400, detail="The password must be 8 to 200 characters"
        )

    lang = _lang(payload.lang)
    existing = _user_by_email(conn, email)
    if existing and existing["email_verified"] and existing["password_hash"]:
        raise HTTPException(status_code=409, detail="That email is already registered")

    taken = conn.execute(
        "SELECT id FROM users WHERE username = ?", (username,)
    ).fetchone()
    if taken and (existing is None or taken["id"] != existing["id"]):
        raise HTTPException(status_code=409, detail="That username is already taken")

    if existing:
        # Either an unverified sign-up being retried, or a legacy author
        # claiming their pins. The address still has to be verified before the
        # account can sign in.
        user_id = existing["id"]
        conn.execute(
            "UPDATE users SET name = ?, username = ?, password_hash = ?,"
            " email_verified = 0, lang = ? WHERE id = ?",
            (name, username, security.hash_password(payload.password), lang, user_id),
        )
    else:
        cursor = conn.execute(
            "INSERT INTO users"
            " (email, name, username, password_hash, email_verified, lang)"
            " VALUES (?, ?, ?, ?, 0, ?)",
            (email, name, username, security.hash_password(payload.password), lang),
        )
        user_id = cursor.lastrowid

    try:
        token = security.create_token(conn, user_id, "verify", security.VERIFY_TTL)
        conn.commit()
    except sqlite3.IntegrityError as error:
        conn.rollback()
        raise HTTPException(
            status_code=409, detail="That email or username is already in use"
        ) from error

    try:
        send_verification(email, name, token)
    except MailError as error:
        raise HTTPException(
            status_code=503,
            detail="The account was created but the verification email could not be sent",
        ) from error

    return Ok(message="Check your email for a verification link.")


@router.post("/verify", response_model=UserOut)
def verify(payload: TokenIn, request: Request, conn: DB) -> UserOut:
    user_id = security.consume_token(conn, "verify", payload.token)
    if user_id is None:
        raise HTTPException(status_code=400, detail="That link is invalid or has expired")
    conn.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (user_id,))
    conn.commit()
    # Clicking the emailed link is proof of the address, so sign that browser
    # in here — but only if it has no session yet. Verification is not a
    # request to replace whoever is already signed in, which is what would
    # happen when the link opens in a browser the reader uses for a different
    # account.
    if not request.session.get("user_id"):
        request.session["user_id"] = user_id
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return _out(row)


@router.post("/resend", response_model=Ok)
def resend(payload: EmailIn, request: Request, conn: DB) -> Ok:
    _allow(request, "resend", limit=3, window=300)
    email = security.normalise_email(payload.email)
    user = _user_by_email(conn, email)
    if user and not user["email_verified"]:
        token = security.create_token(conn, user["id"], "verify", security.VERIFY_TTL)
        conn.commit()
        try:
            send_verification(email, user["name"], token)
        except MailError:
            pass
    return Ok(message="If that address needs verification, a new link has been sent.")


@router.post("/login", response_model=UserOut)
def login(payload: LoginIn, request: Request, conn: DB) -> UserOut:
    _allow(request, "login", limit=10, window=60)
    email = security.normalise_email(payload.email)
    user = _user_by_email(conn, email)
    if user is None or not security.verify_password(user["password_hash"], payload.password):
        raise HTTPException(status_code=401, detail="Wrong email or password")
    if not user["email_verified"]:
        raise HTTPException(status_code=403, detail="email_not_verified")
    request.session["user_id"] = user["id"]
    return _out(user)


@router.post("/logout", response_model=Ok)
def logout(request: Request) -> Ok:
    request.session.clear()
    return Ok()


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    return _out(user)


@router.post("/lang", response_model=UserOut)
def set_lang(payload: LangIn, user: User, conn: DB) -> UserOut:
    """Store the language the signed-in reader chose in the interface."""
    lang = _lang(payload.lang)
    conn.execute("UPDATE users SET lang = ? WHERE id = ?", (lang, user["id"]))
    conn.commit()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    return _out(row)


@router.post("/name", response_model=UserOut)
def change_name(
    payload: NameChangeIn, request: Request, conn: DB, user: User
) -> UserOut:
    _allow(request, "name", limit=5, window=300)
    name = payload.name.strip()
    if not name or len(name) > 80:
        raise HTTPException(
            status_code=400, detail="A display name of up to 80 characters is required"
        )
    if any(character in name for character in "<>&"):
        raise HTTPException(status_code=400, detail="The name contains unsupported characters")
    conn.execute("UPDATE users SET name = ? WHERE id = ?", (name, user["id"]))
    conn.commit()
    return _out(_full_user(conn, user["id"]))


@router.post("/username", response_model=UserOut)
def change_username(
    payload: UsernameChangeIn, request: Request, conn: DB, user: User
) -> UserOut:
    _allow(request, "username", limit=5, window=300)
    username = security.normalise_username(payload.username)
    if not security.valid_username(username):
        raise HTTPException(
            status_code=400,
            detail="A username of 3 to 24 letters, numbers, _ or - is required",
        )
    taken = conn.execute(
        "SELECT id FROM users WHERE username = ? AND id <> ?",
        (username, user["id"]),
    ).fetchone()
    if taken:
        raise HTTPException(status_code=409, detail="That username is already taken")
    try:
        conn.execute(
            "UPDATE users SET username = ? WHERE id = ?", (username, user["id"])
        )
        conn.commit()
    except sqlite3.IntegrityError as error:
        conn.rollback()
        raise HTTPException(
            status_code=409, detail="That username is already taken"
        ) from error
    row = _full_user(conn, user["id"])
    return _out(row)


@router.post("/password", response_model=Ok)
def change_password(
    payload: PasswordChangeIn, request: Request, conn: DB, user: User
) -> Ok:
    _allow(request, "password", limit=5, window=300)
    row = _full_user(conn, user["id"])
    if not security.verify_password(row["password_hash"], payload.current_password):
        raise HTTPException(status_code=403, detail="The current password is not correct")
    if not security.valid_password(payload.new_password):
        raise HTTPException(
            status_code=400, detail="The password must be 8 to 200 characters"
        )
    conn.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (security.hash_password(payload.new_password), user["id"]),
    )
    conn.execute("DELETE FROM tokens WHERE user_id = ? AND kind = 'reset'", (user["id"],))
    conn.commit()
    return Ok(message="Password changed.")


@router.post("/email", response_model=Ok)
def request_email_change(
    payload: EmailChangeIn, request: Request, conn: DB, user: User
) -> Ok:
    _allow(request, "email", limit=3, window=300)
    row = _full_user(conn, user["id"])
    if not security.verify_password(row["password_hash"], payload.password):
        raise HTTPException(status_code=403, detail="The current password is not correct")
    new_email = security.normalise_email(payload.email)
    if not security.valid_email(new_email):
        raise HTTPException(status_code=400, detail="A valid email address is required")
    if new_email == row["email"].lower():
        raise HTTPException(status_code=400, detail="That is already your email address")
    other = conn.execute(
        "SELECT id FROM users WHERE email = ? AND id <> ?", (new_email, user["id"])
    ).fetchone()
    if other:
        raise HTTPException(status_code=409, detail="That email address is already in use")

    token = security.create_email_change(conn, user["id"], new_email)
    conn.commit()
    try:
        send_email_change(new_email, row["name"], token)
    except MailError as error:
        conn.execute(
            "DELETE FROM email_changes WHERE user_id = ? AND used_at IS NULL",
            (user["id"],),
        )
        conn.commit()
        raise HTTPException(
            status_code=503,
            detail="The confirmation email could not be sent",
        ) from error
    return Ok(message="Check the new address for a confirmation link.")


@router.post("/email/confirm", response_model=UserOut)
def confirm_email_change(payload: TokenIn, request: Request, conn: DB) -> UserOut:
    _allow(request, "email-confirm", limit=10, window=300)
    change = security.consume_email_change(conn, payload.token)
    if change is None:
        raise HTTPException(status_code=400, detail="That link is invalid or has expired")
    row = _full_user(conn, change["user_id"])
    if row is None:
        conn.commit()
        raise HTTPException(status_code=400, detail="That link is invalid or has expired")

    new_email = security.normalise_email(change["new_email"])
    other = conn.execute(
        "SELECT id FROM users WHERE email = ? AND id <> ?", (new_email, row["id"])
    ).fetchone()
    if other:
        # Consume the token, but do not move the account to a taken address.
        conn.commit()
        raise HTTPException(status_code=409, detail="That email address is already in use")

    old_email = row["email"]
    conn.execute(
        "UPDATE users SET email = ?, email_verified = 1 WHERE id = ?",
        (new_email, row["id"]),
    )
    conn.execute(
        "DELETE FROM email_changes WHERE user_id = ? AND used_at IS NULL",
        (row["id"],),
    )
    conn.commit()

    try:
        send_email_changed(old_email, row["name"], new_email)
    except MailError:
        pass
    return _out(_full_user(conn, row["id"]))


@router.get("/usage", response_model=ImageUsage)
def image_usage(user: User, conn: DB) -> ImageUsage:
    used, photos = storage.image_usage(conn, user["id"])
    return ImageUsage(
        bytes=used,
        limit_bytes=settings.free_image_bytes,
        photos=photos,
        photo_limit=settings.upload_photo_limit,
    )


@router.post("/forgot", response_model=Ok)
def forgot(payload: EmailIn, request: Request, conn: DB) -> Ok:
    _allow(request, "forgot", limit=3, window=300)
    email = security.normalise_email(payload.email)
    user = _user_by_email(conn, email)
    if user:
        token = security.create_token(conn, user["id"], "reset", security.RESET_TTL)
        conn.commit()
        try:
            send_reset(email, user["name"], token)
        except MailError:
            pass
    # Always the same answer: the caller must not learn whether the address is
    # registered.
    return Ok(message="If that address has an account, a reset link has been sent.")


@router.post("/reset", response_model=Ok)
def reset(payload: ResetIn, conn: DB) -> Ok:
    if not security.valid_password(payload.password):
        raise HTTPException(
            status_code=400, detail="The password must be 8 to 200 characters"
        )
    user_id = security.consume_token(conn, "reset", payload.token)
    if user_id is None:
        raise HTTPException(status_code=400, detail="That link is invalid or has expired")
    conn.execute(
        "UPDATE users SET password_hash = ?, email_verified = 1 WHERE id = ?",
        (security.hash_password(payload.password), user_id),
    )
    conn.execute("DELETE FROM tokens WHERE user_id = ? AND kind = 'reset'", (user_id,))
    conn.commit()
    return Ok(message="Password changed. You can sign in now.")
