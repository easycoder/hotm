"""The public read API: search public pins, and read one pin's text.

This is the small, stable, unauthenticated surface for third parties. It
never reads the session and never returns a private or suspended pin, so any
browser on any origin can call it. The map's own viewport query stays on
`/pins`; these routes answer a different question: which public pins match a
stored-zoom band, a place, a date range and a set of tags.

A pin's `zoom` is the level it was placed at. Choosing a band — for example
4 up to (but not including) 10 — selects the country and town pins without
the street-level ones. The lower bound is inclusive, the upper exclusive,
matching "at and above one level and below another".
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request

from .deps import DB
from .models import PublicPinDetail, PublicPinList, PublicPinRef
from .pins import PIN_SELECT, _fetch, detail, purge_empty_pins

router = APIRouter()

# A public client can ask for "all", but the service will not build an
# unbounded response. The total is always returned, so a caller can raise the
# limit, page with offset, or narrow the query.
MAX_PUBLIC_PINS = 1000
PUBLIC_WHERE = "p.private = 0 AND p.suspended = 0"

# Haversine on the rows already selected by the other filters. `q` is the
# subquery alias; its placeholders are the search latitude twice and longitude.
DISTANCE_SQL = """
    6371000.0 * 2 * asin(min(1.0, sqrt(
        power(sin(radians(q.latitude - ?) / 2), 2) +
        cos(radians(?)) * cos(radians(q.latitude)) *
        power(sin(radians(q.longitude - ?) / 2), 2)
    )))
"""

SORTS = {
    "zoom": "{p}zoom",
    "title": "{p}title COLLATE NOCASE",
    "created": "datetime({p}created_at)",
    "updated": "datetime({p}updated_at)",
    "distance": "distance_m",
}

# Every declared query parameter. Anything else is an area filter:
# `country=Italy`, `state=Tuscany`, `county=Yorkshire`.
KNOWN_PARAMS = {
    "min_zoom", "max_zoom", "tags", "north", "south", "east", "west",
    "near_lat", "near_lng", "radius_m", "radius_km",
    "created_after", "created_before", "updated_after", "updated_before",
    "lang", "has_story", "sort", "limit", "offset",
}

TAG_EXISTS = (
    "EXISTS (SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id"
    " WHERE pt.pin_id = p.id AND t.name = ?)"
)


def _slug(value: str) -> str:
    """A tag-friendly spelling of an area name: `United States` -> united-states."""
    text = unicodedata.normalize("NFKD", value)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _area_filters(request: Request) -> list[tuple[str, str]]:
    """Read the named-area filters: `country=Italy`, `state=Tuscany`.

    The query parameter name is the level and the value is the entity. A pin
    belongs to that area when it carries `level:slug` (preferred), the literal
    `level=slug`, the entity tag alone, both `level` and the entity tag, or is
    the entity pin itself (tagged with the level and titled with the name).
    """
    filters: list[tuple[str, str]] = []
    seen: set[str] = set()
    for key, value in request.query_params.multi_items():
        level = key.strip().lower()
        if level in KNOWN_PARAMS:
            continue
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", level):
            raise HTTPException(
                status_code=400, detail=f"Unknown query parameter '{key}'"
            )
        entity = value.strip()
        if not entity:
            raise HTTPException(
                status_code=400, detail=f"The area filter '{level}' needs a name"
            )
        if len(entity) > 80:
            raise HTTPException(
                status_code=400, detail=f"The area filter '{level}' is too long"
            )
        if level in seen:
            raise HTTPException(
                status_code=400,
                detail=f"Use one value for the area level '{level}'",
            )
        if not _slug(entity):
            raise HTTPException(
                status_code=400,
                detail=f"The area name in '{level}' has no letters or numbers",
            )
        seen.add(level)
        filters.append((level, entity))
    if len(filters) > 5:
        raise HTTPException(status_code=400, detail="Use at most 5 area filters")
    return filters


def _wanted_tags(value: str | None) -> tuple[list[str], list[str]]:
    """Split the tag filter into positive and negated names.

    Positive names keep the map's meaning: a pin matches when it carries any
    one of them. A name written with a leading `-` excludes pins that carry it;
    every negation applies. `store,-country` therefore means "tagged store,
    not tagged country".
    """
    positive: list[str] = []
    negative: list[str] = []
    if not value:
        return positive, negative
    for raw in value.split(","):
        token = raw.strip().lower()
        if not token:
            continue
        if token.startswith("-"):
            name = token[1:].strip()
            if name:
                negative.append(name)
        else:
            positive.append(token)
    return list(dict.fromkeys(positive)), list(dict.fromkeys(negative))


def _parse_when(value: str | None, name: str) -> datetime | None:
    """Read an ISO 8601 date or date-time as UTC, or reject it clearly."""
    if value is None or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=f"{name} must be an ISO 8601 date or date-time",
        ) from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _sql_when(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _sort_keys(value: str | None, centre_given: bool) -> list[tuple[str, str]]:
    """Read a comma-separated sort list; a leading `-` means descending.

    The default is nearest first when a centre is given, otherwise zoom then
    title. Every order gets `id` as a final tie-breaker so paging is stable.
    """
    default = [("distance", "ASC")] if centre_given else [
        ("zoom", "ASC"),
        ("title", "ASC"),
    ]
    if value is None or not value.strip():
        return default
    keys: list[tuple[str, str]] = []
    for raw in value.split(","):
        token = raw.strip()
        if not token:
            continue
        descending = token.startswith("-")
        name = (token[1:] if descending else token).strip().lower()
        if name not in SORTS:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Unknown sort key. Use zoom, title, created, updated or "
                    "distance, each optionally prefixed with '-'."
                ),
            )
        if name == "distance" and not centre_given:
            raise HTTPException(
                status_code=400,
                detail="sort=distance needs near_lat and near_lng",
            )
        pair = (name, "DESC" if descending else "ASC")
        if pair not in keys:
            keys.append(pair)
    return keys or default


def _order_by(keys: list[tuple[str, str]], prefix: str) -> str:
    prefix_dot = f"{prefix}." if prefix else ""
    parts: list[str] = []
    for name, direction in keys:
        expression = (
            "distance_m"
            if name == "distance"
            else SORTS[name].format(p=prefix_dot)
        )
        parts.append(f"{expression} {direction}")
    parts.append(f"{prefix_dot}id ASC")
    return ", ".join(parts)


@router.get("/pins", response_model=PublicPinList, response_model_exclude_none=True)
def public_pins(
    request: Request,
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
        description=(
            "Comma-separated tags. Positive names match any one; a name "
            "prefixed with '-' excludes pins carrying it."
        ),
    ),
    north: float | None = Query(None, ge=-90, le=90, description="Viewport north."),
    south: float | None = Query(None, ge=-90, le=90, description="Viewport south."),
    east: float | None = Query(None, ge=-180, le=180, description="Viewport east."),
    west: float | None = Query(None, ge=-180, le=180, description="Viewport west."),
    near_lat: float | None = Query(
        None, ge=-90, le=90, description="Latitude of the search centre."
    ),
    near_lng: float | None = Query(
        None, ge=-180, le=180, description="Longitude of the search centre."
    ),
    radius_m: float | None = Query(
        None, gt=0, le=20_000_000, description="Radius around the centre, in metres."
    ),
    radius_km: float | None = Query(
        None, gt=0, le=20_000, description="Radius around the centre, in kilometres."
    ),
    created_after: str | None = Query(
        None, max_length=40, description="Created at or after this ISO 8601 time."
    ),
    created_before: str | None = Query(
        None, max_length=40, description="Created before this ISO 8601 time."
    ),
    updated_after: str | None = Query(
        None, max_length=40, description="Updated at or after this ISO 8601 time."
    ),
    updated_before: str | None = Query(
        None, max_length=40, description="Updated before this ISO 8601 time."
    ),
    lang: str | None = Query(
        None, min_length=2, max_length=16, description="Exact pin language."
    ),
    has_story: bool | None = Query(
        None, description="True for pins with a story, false for empty ones."
    ),
    sort: str | None = Query(
        None,
        max_length=80,
        description=(
            "Comma-separated order keys: zoom, title, created, updated or "
            "distance. Prefix a key with '-' for descending. Defaults to "
            "distance when a centre is given, otherwise zoom,title."
        ),
    ),
    limit: int | None = Query(
        None,
        ge=1,
        le=MAX_PUBLIC_PINS,
        description="How many pins to return; omit for all (up to 1000).",
    ),
    offset: int = Query(
        0, ge=0, le=100_000, description="How many matches to skip."
    ),
) -> PublicPinList:
    """Search public pins by zoom band, place, dates, language and tags.

    Private and suspended pins are never included. The lower date bound is
    inclusive and the upper bound exclusive. `tags=store,-country` selects
    pins tagged store that are not tagged country; a bare `tags=-country`
    selects everything else. With a centre and radius, each result carries
    `distance_m` and the default order is nearest first.
    """
    purge_empty_pins(conn)

    if max_zoom <= min_zoom:
        raise HTTPException(
            status_code=400,
            detail="max_zoom must be greater than min_zoom",
        )

    bounds = (north, south, east, west)
    if any(value is not None for value in bounds) and not all(
        value is not None for value in bounds
    ):
        raise HTTPException(status_code=400, detail="Supply all four bounds or none")
    if north is not None and south is not None and south > north:
        raise HTTPException(status_code=400, detail="south must not exceed north")
    if west is not None and east is not None and west > east:
        raise HTTPException(status_code=400, detail="west must not exceed east")

    centre_given = near_lat is not None or near_lng is not None
    if centre_given and (near_lat is None or near_lng is None):
        raise HTTPException(
            status_code=400, detail="Supply near_lat and near_lng together"
        )
    if radius_m is not None and radius_km is not None:
        raise HTTPException(
            status_code=400, detail="Use radius_m or radius_km, not both"
        )
    if centre_given and radius_m is None and radius_km is None:
        raise HTTPException(
            status_code=400, detail="A radius is required with near_lat and near_lng"
        )
    if not centre_given and (radius_m is not None or radius_km is not None):
        raise HTTPException(
            status_code=400, detail="A radius needs near_lat and near_lng"
        )
    radius = (
        radius_m
        if radius_m is not None
        else (radius_km * 1000 if radius_km is not None else None)
    )

    sort_keys = _sort_keys(sort, centre_given)

    created_from = _parse_when(created_after, "created_after")
    created_to = _parse_when(created_before, "created_before")
    updated_from = _parse_when(updated_after, "updated_after")
    updated_to = _parse_when(updated_before, "updated_before")
    for start, end, name in (
        (created_from, created_to, "created"),
        (updated_from, updated_to, "updated"),
    ):
        if start is not None and end is not None and start >= end:
            raise HTTPException(
                status_code=400,
                detail=f"{name}_before must be later than {name}_after",
            )

    positive_tags, negative_tags = _wanted_tags(tags)
    area_filters = _area_filters(request)

    where = [PUBLIC_WHERE, "p.zoom >= ?", "p.zoom < ?"]
    params: list[float | int | str] = [min_zoom, max_zoom]

    if north is not None:
        where.append("p.latitude BETWEEN ? AND ?")
        params.extend([south, north])
        where.append("p.longitude BETWEEN ? AND ?")
        params.extend([west, east])

    for names, negated in ((positive_tags, False), (negative_tags, True)):
        if not names:
            continue
        marks = ",".join("?" for _ in names)
        clause = "NOT EXISTS" if negated else "EXISTS"
        where.append(
            f"{clause} (SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id"
            f" WHERE pt.pin_id = p.id AND t.name IN ({marks}))"
        )
        params.extend(names)

    for level, entity in area_filters:
        slug = _slug(entity)
        label = entity.lower()
        where.append(
            "(EXISTS (SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id"
            " WHERE pt.pin_id = p.id AND t.name IN (?, ?, ?))"
            f" OR ({TAG_EXISTS} AND {TAG_EXISTS})"
            f" OR ({TAG_EXISTS} AND instr(lower(trim(p.title)), ?) = 1))"
        )
        params.extend([
            f"{level}:{slug}",
            f"{level}={slug}",
            slug,
            level,
            slug,
            level,
            label,
        ])

    if created_from is not None:
        where.append("datetime(p.created_at) >= datetime(?)")
        params.append(_sql_when(created_from))
    if created_to is not None:
        where.append("datetime(p.created_at) < datetime(?)")
        params.append(_sql_when(created_to))
    if updated_from is not None:
        where.append("datetime(p.updated_at) >= datetime(?)")
        params.append(_sql_when(updated_from))
    if updated_to is not None:
        where.append("datetime(p.updated_at) < datetime(?)")
        params.append(_sql_when(updated_to))
    if lang:
        where.append("p.lang = ?")
        params.append(lang.strip().lower())
    if has_story is True:
        where.append("trim(coalesce(p.story, '')) <> ''")
    elif has_story is False:
        where.append("trim(coalesce(p.story, '')) = ''")

    clause = " AND ".join(where)
    effective_limit = limit if limit is not None else MAX_PUBLIC_PINS

    if centre_given:
        inner = (
            f"SELECT q.*, {DISTANCE_SQL} AS distance_m"
            f" FROM ({PIN_SELECT} WHERE {clause}) AS q"
        )
        distance_params: list[float] = [near_lat, near_lat, near_lng]
        total = conn.execute(
            f"SELECT count(*) FROM ({inner}) WHERE distance_m <= ?",
            [*distance_params, *params, radius],
        ).fetchone()[0]
        order = _order_by(sort_keys, "")
        rows = conn.execute(
            f"SELECT * FROM ({inner}) WHERE distance_m <= ?"
            f" ORDER BY {order} LIMIT ? OFFSET ?",
            [*distance_params, *params, radius, effective_limit, offset],
        ).fetchall()
    else:
        total = conn.execute(
            f"SELECT count(*) FROM pins p WHERE {clause}", params
        ).fetchone()[0]
        order = _order_by(sort_keys, "p")
        rows = conn.execute(
            f"{PIN_SELECT} WHERE {clause} ORDER BY {order} LIMIT ? OFFSET ?",
            [*params, effective_limit, offset],
        ).fetchall()

    return PublicPinList(
        pins=[
            PublicPinRef(
                id=row["id"],
                title=row["title"],
                distance_m=round(row["distance_m"], 1) if centre_given else None,
            )
            for row in rows
        ],
        total=total,
        offset=offset,
        limit=effective_limit,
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
        source=row["source"] or "",
        sources=full.sources,
        tags=full.tags,
        origin=row["origin"] or "ui",
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        story=full.story,
        rows=full.rows,
    )
