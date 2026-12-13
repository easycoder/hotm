"""Machine-to-machine write API.

Each write is deliberately one pin per request. Authentication is a Bearer
personal access token, never the browser cookie; `/public` stays read-only.
A token may create pins, and may update its own account's pins; an admin
token keeps the admin's cross-owner override. Non-admin tokens never update
another account's pin.
"""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request, Response

from . import pins
from .config import settings
from .deps import ApiPrincipal, DB, PinsWriter
from .models import PinCreate, PinDetail, PinPreview, PinUpdate

router = APIRouter()

# One uvicorn worker serves this app. A multi-worker deployment needs a shared
# limiter; until then this still stops one token hammering the create route.
_attempts: dict[int, list[float]] = {}


def _allow(principal: ApiPrincipal, request: Request) -> None:
    limit = max(1, settings.api_write_per_minute)
    now = time.time()
    bucket = [stamp for stamp in _attempts.get(principal.token_id, []) if now - stamp < 60]
    if len(bucket) >= limit:
        raise HTTPException(
            status_code=429,
            detail="Too many writes; wait a minute",
            headers={"Retry-After": "60"},
        )
    bucket.append(now)
    _attempts[principal.token_id] = bucket


@router.post("/pins/preview", response_model=PinPreview)
def preview_pin_v1(
    payload: PinCreate,
    principal: PinsWriter,
    conn: DB,
) -> PinPreview:
    return pins.preview_pin_for_api(conn, principal, payload)


@router.post("/pins", response_model=PinDetail, status_code=201)
def create_pin_v1(
    payload: PinCreate,
    request: Request,
    response: Response,
    principal: PinsWriter,
    conn: DB,
) -> PinDetail:
    _allow(principal, request)
    return pins.create_pin_for_api(conn, principal, payload, response)


@router.patch("/pins/{pin_id}", response_model=PinDetail)
def update_pin_v1(
    pin_id: int,
    payload: PinUpdate,
    request: Request,
    principal: PinsWriter,
    conn: DB,
) -> PinDetail:
    """Update one pin with a Bearer token, using the same ownership rules.

    `pins:write` covers this route for existing tokens. The token owner is the
    acting account: a non-admin may update only its own pins, while an admin
    token may update any pin, exactly as the admin session route does.
    """
    _allow(principal, request)
    result = pins.update_pin(pin_id, payload, conn, principal.user)
    conn.execute(
        """
        INSERT INTO api_audit (user_id, token_id, action, pin_id, outcome)
        VALUES (?, ?, 'update_pin', ?, 'updated')
        """,
        (principal.user["id"], principal.token_id, pin_id),
    )
    conn.commit()
    return result
