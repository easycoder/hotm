"""Uploaded story photographs.

The browser resizes and re-encodes a picture before it gets here, so this
endpoint only has to check that the bytes really are an image, keep them out of
a filename a reader can choose, and record where they went. Files live under
the media directory, which FastAPI already serves at `/media`.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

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


@router.post("/media", response_model=MediaOut, status_code=201)
def upload_media(
    conn: DB,
    user: User,
    file: UploadFile = File(...),
    width: int | None = Form(None),
    height: int | None = Form(None),
) -> MediaOut:
    data = file.file.read(MAX_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The image is larger than 12 MB")
    identified = _identify(data)
    if identified is None:
        raise HTTPException(status_code=400, detail="That is not a JPEG, PNG or WebP image")
    mime, extension = identified

    used, _ = storage.image_usage(conn, user["id"])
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
