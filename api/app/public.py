"""The public read API: pins by zoom band, and one pin's text by id.

This is the small, stable, unauthenticated surface for third parties. It
never reads the session and never returns a private or suspended pin, so any
browser on any origin can call it. The map's own viewport query stays on
`/pins`; these routes answer a different question: which pins belong to a
range of levels, optionally carrying one of a set of tags.

A pin's `zoom` is the level it was placed at. Choosing a band — for example
4 up to (but not including) 10 — selects the country and town pins without
the street-level ones. The lower bound is inclusive, the upper exclusive,
matching "at and above one level and below another".
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from .deps import DB
from .models import PublicPinDetail, PublicPinList, PublicPinRef
from .pins import PIN_SELECT, _fetch, detail, purge_empty_pins

router = APIRouter()

# A public client can ask for "all", but the service will not build an
# unbounded response. The total is always returned, so a caller can raise the
# limit or narrow the band and tags.
MAX_PUBLIC_PINS = 1000
PUBLIC_WHERE = "p.private = 0 AND p.suspended = 0"


def _wanted_tags(value: str | None) -> list[str]:
    """Read the comma-separated tag filter the same way `/pins` does.

    A pin matches when it carries any one of the listed tags, not all of them.
    """
    if not value:
        return []
    return list(
        dict.fromkeys(tag.strip().lower() for tag in value.split(",") if tag.strip())
    )


@router.get("/pins", response_model=PublicPinList)
def public_pins(
    conn: DB,
    min_zoom: int = Query(
        0, ge=0, le=22, description="Lowest pin zoom to include (inclusive)."
    ),
    max_zoom: int = Query(
        23,
        ge=1,
        le=23,
        description="First pin zoom to leave out (exclusive).",
    ),
    tags: str | None = Query(
        None,
        max_length=500,
        description="Comma-separated tags; a pin needs any one of them.",
    ),
    limit: int | None = Query(
        None,
        ge=1,
        le=MAX_PUBLIC_PINS,
        description="How many pins to return; omit for all (up to 1000).",
    ),
) -> PublicPinList:
    """Pins whose stored zoom is at or above `min_zoom` and below `max_zoom`.

    Private and suspended pins are never included. Results are ordered by
    zoom, then title, so the same query always returns the same order.
    `total` is the number of matches before `limit`, and is how a caller
    knows to raise the limit or narrow the query.
    """
    purge_empty_pins(conn)

    if max_zoom <= min_zoom:
        raise HTTPException(
            status_code=400,
            detail="max_zoom must be greater than min_zoom",
        )

    where = [PUBLIC_WHERE, "p.zoom >= ?", "p.zoom < ?"]
    params: list[float | int | str] = [min_zoom, max_zoom]

    wanted = _wanted_tags(tags)
    if wanted:
        marks = ",".join("?" for _ in wanted)
        where.append(
            "EXISTS (SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id"
            f" WHERE pt.pin_id = p.id AND t.name IN ({marks}))"
        )
        params.extend(wanted)

    clause = " AND ".join(where)
    total = conn.execute(
        f"SELECT count(*) FROM pins p WHERE {clause}", params
    ).fetchone()[0]

    rows = conn.execute(
        f"{PIN_SELECT} WHERE {clause}"
        " ORDER BY p.zoom ASC, p.title COLLATE NOCASE ASC, p.id ASC"
        + (" LIMIT ?" if limit is not None else ""),
        params if limit is None else [*params, limit],
    ).fetchall()

    return PublicPinList(
        pins=[PublicPinRef(id=row["id"], title=row["title"]) for row in rows],
        total=total,
    )


@router.get("/pins/{pin_id}", response_model=PublicPinDetail)
def public_pin(pin_id: int, conn: DB) -> PublicPinDetail:
    """One public pin's title, author, tags, dates and full text.

    The story is returned both as one Markdown document and as the typed rows
    the editor uses, so an image's URL, alt text and caption travel with it.
    Anything private or suspended answers 404, exactly as it does elsewhere,
    so the public API cannot be used to confirm that such a pin exists.
    """
    purge_empty_pins(conn)

    row = _fetch(conn, pin_id)
    if row is None or row["private"] or row["suspended"]:
        raise HTTPException(status_code=404, detail="Pin not found")

    full = detail(row, None)
    return PublicPinDetail(
        id=row["id"],
        title=row["title"],
        author=full.author,
        lang=row["lang"],
        zoom=row["zoom"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        tags=full.tags,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        story=full.story,
        rows=full.rows,
    )
