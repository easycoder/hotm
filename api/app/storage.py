"""Uploaded image storage per account.

Remote image links are deliberately not counted: the bytes live somewhere
else. Only files recorded in `media` are measured, which keeps the account
usage honest without trusting a client-sent size.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .config import settings


def image_usage(conn: sqlite3.Connection, user_id: int) -> tuple[int, int]:
    rows = conn.execute(
        "SELECT path FROM media WHERE user_id = ?", (user_id,)
    ).fetchall()
    root = settings.media_dir.resolve()
    total = 0
    photos = 0
    for row in rows:
        photos += 1
        path = (settings.media_dir / row["path"]).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            continue
        try:
            total += path.stat().st_size
        except OSError:
            pass
    return total, photos
