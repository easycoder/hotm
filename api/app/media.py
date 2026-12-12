"""Uploaded story photographs — for the map page only.

The public API is deliberately URL-only: an image row must point at a hosted
photograph. Accepting bytes from API clients would let a sudden import fill the
server's disk, so this route is hidden from OpenAPI and accepts a request only
when it comes from the map page's own origin. The page resizes and re-encodes
the picture before sending it, and each account may add a configurable number
of files (50 by default) within the byte allowance.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from .config import settings
from . import storage
from .deps import DB, User
from .models import MediaOut

router = APIRouter()

MAX_BYTES = 12 * 1024 * 1024

# The file's own bytes decide the type and extension, not the client's header.
_SIGNATURES = (
    ("image/jpeg", "jpg", lambda data: data.startswith(b"\xff\xd8\xff")),
    ("image/png", "png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    (
        "image/webp",
        "webp",
        lambda data: data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    ),
)


def _identify(data: bytes) -> tuple[str, str] | None:
    for mime, extension, test in _SIGNATURES:
        if test(data):
            return mime, extension
    return None


def _size(value: int | None) -> int | None:
    if value is None or value < 1:
        return None
    return min(value, 20000)


def _from_map_page(request: Request) -> bool:
    """Whether the request carries the browser's own origin for the map page.

    This is a policy gate, not a security boundary: the point is that the API
    is URL-only, so a script that simply follows the API documentation cannot
    upload. A browser sends `Origin` on a cross-origin POST and `Referer` on a
    same-origin one; either is enough.
    """
    origin = request.headers.get("origin") or ""
    referer = request.headers.get("referer") or ""
    for allowed in settings.ui_origins:
        if origin == allowed:
            return True
        if referer == allowed or referer.startswith(allowed + "/"):
            return True
    return False


@router.post("/media", response_model=MediaOut, status_code=201, include_in_schema=False)
def upload_media(
    request: Request,
    conn: DB,
    user: User,
    file: UploadFile = File(...),
    width: int | None = Form(None),
    height: int | None = Form(None),
) -> MediaOut:
    if not _from_map_page(request):
        raise HTTPException(
            status_code=403,
            detail=(
                "Photographs can only be uploaded from the map page; "
                "supply an image URL instead"
            ),
        )

    used, photos = storage.image_usage(conn, user["id"])
    if settings.upload_photo_limit > 0 and photos >= settings.upload_photo_limit:
        raise HTTPException(
            status_code=413,
            detail=(
                f"You can have at most {settings.upload_photo_limit} uploaded "
                "photographs; use an image link instead"
            ),
        )

    data = file.file.read(MAX_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The image is larger than 12 MB")
    identified = _identify(data)
    if identified is None:
        raise HTTPException(status_code=400, detail="That is not a JPEG, PNG or WebP image")
    mime, extension = identified

    if settings.free_image_bytes > 0 and used + len(data) > settings.free_image_bytes:
        limit_mb = settings.free_image_bytes // (1024 * 1024)
        raise HTTPException(
            status_code=413,
            detail=(
                f"Your {limit_mb} MB image storage is full; "
                "use an image link instead"
            ),
        )

    now = datetime.now(timezone.utc)
    folder = settings.media_dir / "uploads" / f"{now.year:04d}" / f"{now.month:02d}"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(12)}.{extension}"
    path = folder / name
    path.write_bytes(data)

    relative = f"uploads/{now.year:04d}/{now.month:02d}/{name}"
    cursor = conn.execute(
        """
        INSERT INTO media (user_id, path, mime, width, height)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user["id"], relative, mime, _size(width), _size(height)),
    )
    conn.commit()
    url = f"{settings.public_api_url}/media/{relative}"
    return MediaOut(
        id=cursor.lastrowid,
        url=url,
        width=_size(width),
        height=_size(height),
    )
