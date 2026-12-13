"""Pins: the public read API and the owner-only writes.

The browser's REST vocabulary is GET and POST only, so update and delete have
POST aliases (`/pins/{id}/update`, `/pins/{id}/delete`) beside the PATCH and
DELETE routes. Keeping both means a future REST client does not need a change
of URL.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import re
import secrets
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import markdown as markdown_lib
from fastapi import APIRouter, HTTPException, Query, Response

from . import story as story_lib
from .config import settings
from .deps import ApiPrincipal, DB, CurrentUser, User
from .internal import send_internal
from .models import (
    Ok, PinCreate, PinDetail, PinPage, PinPreview, PinSource, PinSummary, PinUpdate,
    StoryRow, TagCount,
)

try:
    import nh3
except ImportError:  # pragma: no cover
    nh3 = None

router = APIRouter()

ALLOWED_TAGS = {
    "a", "b", "blockquote", "br", "code", "div", "em", "figcaption", "figure",
    "h1", "h2", "h3", "h4", "hr", "i", "img", "li", "ol", "p", "pre", "span",
    "strong", "u", "ul",
}
ALLOWED_ATTRIBUTES = {
    "*": {"class", "style"},
    "a": {"href", "title", "data-pin"},
    "img": {"src", "alt", "title", "width", "height"},
}

# A story can link to another pin with ordinary Markdown: `[the mill](pin:42)`.
# The stored link is rewritten to a query the page already understands, so the
# reader follows it on the same page and the document-level click handler can
# open the pin without a reload.
_PIN_LINK = re.compile(r'<a href="pin:(\d+)"')
MAX_STORY_ROWS = 60


def sanitize_html(value: str) -> str:
    if nh3 is None:
        return value
    return nh3.clean(
        value,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )


def absolute_media(value: str, story_format: str) -> str:
    if not settings.public_api_url:
        return value
    if story_format == "html":
        return (
            value.replace('src="/media/', f'src="{settings.public_api_url}/media/')
            .replace("src='/media/", f"src='{settings.public_api_url}/media/")
            .replace('href="/media/', f'href="{settings.public_api_url}/media/')
        )
    return value.replace("](/media/", f"]({settings.public_api_url}/media/")


def absolute_url(value: str) -> str:
    if settings.public_api_url and value.startswith("/media/"):
        return settings.public_api_url + value
    return value


def pin_links(value: str) -> str:
    return _PIN_LINK.sub(
        lambda match: (
            f'<a href="?pin={match.group(1)}" data-pin="{match.group(1)}"'
        ),
        value,
    )


def render_markdown(value: str) -> str:
    rendered = markdown_lib.markdown(
        value, extensions=["extra", "sane_lists"]
    )
    return pin_links(rendered)


def row_tags(row: sqlite3.Row) -> list[str]:
    raw = row["tags"] or ""
    return sorted({tag for tag in raw.split(",") if tag})


def sources_json(sources) -> str:
    """Store the source links as the compact JSON the `sources` column holds."""
    if not sources:
        return "[]"
    items = [
        item if isinstance(item, dict) else item.model_dump()
        for item in sources
    ]
    return json.dumps(items, separators=(",", ":"))


def row_sources(row: sqlite3.Row) -> list[PinSource]:
    """Read stored source links, ignoring a row written by an older release."""
    try:
        data = json.loads(row["sources"] or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    sources: list[PinSource] = []
    for item in data:
        try:
            sources.append(PinSource(**item))
        except (TypeError, ValueError):
            continue
    return sources


def summary(
    row: sqlite3.Row, viewer_id: int | None, viewer_admin: bool = False
) -> PinSummary:
    return PinSummary(
        id=row["id"],
        lang=row["lang"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        zoom=row["zoom"],
        title=row["title"],
        source=row["source"] or "",
        sources=row_sources(row),
        author="" if row["owner_admin"] else row["author"],
        tags=row_tags(row),
        private=bool(row["private"]),
        story_format=row["story_format"],
        mine=bool(viewer_id and row["user_id"] == viewer_id),
        can_edit=bool(
            viewer_id
            and (row["user_id"] == viewer_id or viewer_admin)
        ),
        suspended=bool(row["suspended"]),
    )


def render_row(row: dict) -> str:
    """One stored row as HTML, before sanitising."""
    kind = row.get("format")
    if kind == "text":
        return render_markdown(row.get("markdown", ""))
    if kind in ("heading1", "heading2", "heading3"):
        level = kind[-1]
        return f"<h{level}>{html.escape(row.get('text', ''))}</h{level}>"
    if kind == "image":
        src = html.escape(row.get("src", ""), quote=True)
        alt = html.escape(row.get("alt", ""), quote=True)
        layout = row.get("layout", "full")
        width = row.get("width") or {"full": 100, "left": 40, "right": 40, "center": 50}[
            layout if layout in ("full", "left", "right", "center") else "full"
        ]
        body = render_markdown(row.get("markdown", "")) if row.get("markdown") else ""
        if layout in ("left", "right") and body:
            return (
                f'<div class="story-image-row story-image-{layout}"'
                f' style="--story-image-size:{width}%">'
                f'<figure class="story-image"><img src="{src}" alt="{alt}"></figure>'
                f'<div class="story-image-text">{body}</div>'
                "</div>"
            )
        if layout == "center" or (layout in ("left", "right") and not body):
            return (
                f'<figure class="story-image story-image-{layout}"'
                f' style="width:{width}%"><img src="{src}" alt="{alt}"></figure>'
            )
        return (
            '<figure class="story-image story-image-full">'
            f'<img src="{src}" alt="{alt}"></figure>'
        )
    # Version-2 shapes that a stored envelope may still carry.
    if kind == "heading":
        return f"<h2>{html.escape(row.get('text', ''))}</h2>"
    if kind == "fact":
        label = html.escape(row.get("label", ""))
        value = html.escape(row.get("value", ""))
        return f'<p class="story-fact"><strong>{label}:</strong> {value}</p>'
    if kind == "link":
        text = html.escape(row.get("text", ""))
        url = html.escape(row.get("url", ""))
        return f'<p><a href="{url}">{text}</a></p>'
    if kind == "list":
        parts = []
        if row.get("label"):
            parts.append(
                f'<p class="story-list-label"><strong>{html.escape(row["label"])}</strong></p>'
            )
        items = []
        for item in row.get("items", []):
            text = html.escape(item.get("text", ""))
            if item.get("pin"):
                text = f'<a href="?pin={item["pin"]}" data-pin="{item["pin"]}">{text}</a>'
            items.append(f"<li>{text}</li>")
        parts.append("<ul>" + "".join(items) + "</ul>")
        return "".join(parts)
    return ""


def detail(
    row: sqlite3.Row, viewer_id: int | None, viewer_admin: bool = False
) -> PinDetail:
    base = summary(row, viewer_id, viewer_admin)
    rows = story_lib.rows_of(row["story"], row["story_format"])
    rendered = "".join(render_row(item) for item in rows)
    story_rows = []
    for item in rows:
        copy = dict(item)
        # Fill every optional field, so a client never has to tell a missing
        # value from null: a text row has an empty `src`, an image row an empty
        # `markdown`, and so on. The editor reads these directly.
        for field in ("markdown", "text", "src", "alt", "layout",
                      "label", "value", "url"):
            copy.setdefault(field, "")
        copy.setdefault("width", 0)
        copy.setdefault("items", [])
        if copy.get("format") == "text":
            copy["markdown"] = absolute_media(copy.get("markdown", ""), "markdown")
        elif copy.get("format") == "image":
            copy["src"] = absolute_url(copy.get("src", ""))
        elif copy.get("markdown"):
            copy["markdown"] = absolute_media(copy["markdown"], "markdown")
        story_rows.append(StoryRow(**copy))
    return PinDetail(
        **base.model_dump(),
        story=absolute_media(story_lib.markdown_of(rows), "markdown"),
        story_html=absolute_media(sanitize_html(rendered), "html"),
        rows=story_rows,
    )


PIN_SELECT = """
    SELECT p.*, u.name AS author, u.is_admin AS owner_admin,
           (SELECT group_concat(t.name, ',')
              FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id
             WHERE pt.pin_id = p.id) AS tags
      FROM pins p
      JOIN users u ON u.id = p.user_id
"""


def _fetch(conn: sqlite3.Connection, pin_id: int) -> sqlite3.Row | None:
    return conn.execute(f"{PIN_SELECT} WHERE p.id = ?", (pin_id,)).fetchone()


def _clean_tags(tags: list[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        value = tag.strip().lower()
        if value and value not in cleaned:
            cleaned.append(value)
    if len(cleaned) > 5:
        raise HTTPException(status_code=400, detail="At most 5 tags are allowed")
    if any(len(tag) > 40 for tag in cleaned):
        raise HTTPException(status_code=400, detail="A tag must be 40 characters or fewer")
    return cleaned


def _set_tags(conn: sqlite3.Connection, pin_id: int, tags: list[str]) -> None:
    conn.execute("DELETE FROM pin_tags WHERE pin_id = ?", (pin_id,))
    for name in _clean_tags(tags):
        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]
        conn.execute(
            "INSERT OR IGNORE INTO pin_tags (pin_id, tag_id) VALUES (?, ?)",
            (pin_id, tag_id),
        )


def _validate_pin(
    latitude: float,
    longitude: float,
    zoom: int,
    title: str,
    story: str,
    story_format: str,
) -> None:
    if not -90 <= latitude <= 90:
        raise HTTPException(status_code=400, detail="latitude must be between -90 and 90")
    if not -180 <= longitude <= 180:
        raise HTTPException(status_code=400, detail="longitude must be between -180 and 180")
    if not 0 <= zoom <= 22:
        raise HTTPException(status_code=400, detail="zoom must be between 0 and 22")
    if not title.strip() or len(title) > 200:
        raise HTTPException(status_code=400, detail="A title of up to 200 characters is required")
    if len(story) > 50000:
        raise HTTPException(status_code=400, detail="The story is too long")
    if story_format not in ("markdown", "html"):
        raise HTTPException(status_code=400, detail="story_format must be markdown or html")


def _validate_story_rows(rows: list[dict]) -> None:
    if len(rows) > MAX_STORY_ROWS:
        raise HTTPException(
            status_code=400,
            detail=f"A story may have at most {MAX_STORY_ROWS} rows",
        )
    for row in rows:
        if row.get("format") != "image":
            continue
        src = row.get("src") or ""
        if not (
            src.startswith("/media/")
            or src.startswith("http://")
            or src.startswith("https://")
        ):
            raise HTTPException(status_code=400, detail="An image needs a valid URL")
        if len(row.get("alt") or "") > 500:
            raise HTTPException(status_code=400, detail="An image description is too long")


def _stored_story(rows: list[dict] | None, story: str, story_format: str) -> str:
    if rows is not None:
        stored = story_lib.wrap(rows)
        parsed = story_lib.parse(stored) or []
    else:
        stored = story_lib.wrap(story_lib.rows_of(story, story_format))
        parsed = story_lib.parse(stored) or []
    _validate_story_rows(parsed)
    return stored


def purge_empty_pins(conn: sqlite3.Connection) -> int:
    """Delete empty pins older than the configured age.

    This is a lazy sweep: it runs whenever pins are read, so an empty pin
    disappears the next time somebody looks at the map rather than waiting for
    a cron job. `created_at` decides the age; a pin that has gained a story is
    no longer a candidate.
    """
    if settings.empty_pin_days <= 0:
        return 0

    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.empty_pin_days)
    rows = conn.execute(
        "SELECT id, created_at FROM pins WHERE trim(coalesce(story, '')) = ''"
    ).fetchall()

    doomed: list[int] = []
    for row in rows:
        raw = (row["created_at"] or "").strip()
        try:
            created = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created < cutoff:
            doomed.append(row["id"])

    if not doomed:
        return 0

    conn.executemany("DELETE FROM pins WHERE id = ?", [(pin_id,) for pin_id in doomed])
    # Tags are shared between pins; remove the ones no pin uses any more.
    conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM pin_tags)")
    conn.commit()
    return len(doomed)


def _own(
    conn: sqlite3.Connection,
    pin_id: int,
    user_id: int,
    allow_suspended: bool = False,
    is_admin: bool = False,
) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM pins WHERE id = ?", (pin_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Pin not found")
    if row["user_id"] != user_id and not is_admin:
        raise HTTPException(status_code=403, detail="That pin belongs to somebody else")
    if row["suspended"] and not allow_suspended and not is_admin:
        raise HTTPException(
            status_code=403,
            detail="This pin is suspended while a report is investigated",
        )
    return row


def _delete_pin(conn: sqlite3.Connection, pin_id: int, user: sqlite3.Row) -> None:
    """Delete a pin and close any reports it still has open.

    The owner may delete a suspended pin; that ends the investigation rather
    than leaving an unresolvable report behind. Reporters are told through the
    normal internal messages.
    """
    row = _own(
        conn, pin_id, user["id"], allow_suspended=True,
        is_admin=bool(user["is_admin"]),
    )
    reports = conn.execute(
        """
        SELECT id, reporter_id, pin_title
          FROM reports
         WHERE pin_id = ? AND status IN ('open', 'pending')
        """,
        (pin_id,),
    ).fetchall()
    for report in reports:
        conn.execute(
            """
            UPDATE reports
               SET status = 'dismissed', resolved_at = datetime('now')
             WHERE id = ?
            """,
            (report["id"],),
        )
        send_internal(
            conn,
            user["id"],
            user["name"],
            report["reporter_id"],
            None,
            f'The pin "{report["pin_title"] or row["title"]}" was deleted by '
            + ("an administrator" if user["is_admin"] else "its owner")
            + ", so your report has been closed.",
        )
    conn.execute("DELETE FROM pins WHERE id = ?", (pin_id,))
    conn.commit()


SEED_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _rank(seed: str, pin_id: int) -> str:
    """A stable, seed-dependent ordering without keeping server-side state."""
    return hashlib.sha256(f"{seed}:{pin_id}".encode("utf-8")).hexdigest()


@router.get("/pins", response_model=PinPage)
def list_pins(
    conn: DB,
    user: CurrentUser,
    north: float | None = Query(None, ge=-90, le=90),
    south: float | None = Query(None, ge=-90, le=90),
    east: float | None = Query(None, ge=-180, le=180),
    west: float | None = Query(None, ge=-180, le=180),
    zoom: int | None = Query(None, ge=0, le=22),
    limit: int = Query(settings.pin_limit, ge=1, le=100),
    seed: str | None = Query(None, min_length=1, max_length=64),
    tags: str | None = Query(None, max_length=500),
) -> PinPage:
    """Pins for a viewport, filled level by level from the current zoom upward.

    A pin at a lower zoom is not a candidate: a country pin disappears as soon
    as the reader zooms past the level it was created at. At each level the
    pins are ordered by a hash of the seed and the pin id, so the same seed
    gives the same sample while panning; the client sends a new seed when the
    reader asks for "more". When a level has more pins than the remaining
    slots, only the first of that ordering are returned and `has_more` is set.
    """
    purge_empty_pins(conn)

    bounds = (north, south, east, west)
    if any(value is not None for value in bounds) and not all(
        value is not None for value in bounds
    ):
        raise HTTPException(status_code=400, detail="Supply all four bounds or none")
    if north is not None and south is not None and south > north:
        raise HTTPException(status_code=400, detail="south must not exceed north")
    if west is not None and east is not None and west > east:
        raise HTTPException(status_code=400, detail="west must not exceed east")
    if seed is not None and not SEED_RE.match(seed):
        raise HTTPException(status_code=400, detail="Invalid seed")
    selected_seed = seed or secrets.token_hex(8)

    viewer_id = user["id"] if user else None
    viewer_admin = bool(user and user["is_admin"])
    where: list[str] = []
    params: list[float | int] = []
    if viewer_admin:
        pass
    elif viewer_id:
        where.append("(p.suspended = 0 OR p.user_id = ?)")
        params.append(viewer_id)
        where.append("(p.private = 0 OR p.user_id = ?)")
        params.append(viewer_id)
    else:
        where.append("p.suspended = 0")
        where.append("p.private = 0")

    if north is not None:
        where.append("p.latitude BETWEEN ? AND ?")
        params.extend([south, north])
        where.append("p.longitude BETWEEN ? AND ?")
        params.extend([west, east])
    if zoom is not None:
        where.append("p.zoom >= ?")
        params.append(max(0, zoom - settings.zoom_window))
    if tags:
        wanted = list(dict.fromkeys(
            tag.strip().lower() for tag in tags.split(",") if tag.strip()
        ))
        if wanted:
            marks = ",".join("?" for _ in wanted)
            where.append(
                "EXISTS (SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id"
                f" WHERE pt.pin_id = p.id AND t.name IN ({marks}))"
            )
            params.extend(wanted)

    rows = conn.execute(
        f"{PIN_SELECT} WHERE {' AND '.join(where)}", params
    ).fetchall()

    levels: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        levels[row["zoom"]].append(row)

    chosen: list[sqlite3.Row] = []
    for level in sorted(levels):
        if len(chosen) >= limit:
            break
        bucket = levels[level]
        bucket.sort(key=lambda row: _rank(selected_seed, row["id"]))
        chosen.extend(bucket[: max(0, limit - len(chosen))])

    return PinPage(
        pins=[summary(row, viewer_id, viewer_admin) for row in chosen],
        has_more=len(rows) > len(chosen),
        total=len(rows),
        limit=limit,
        seed=selected_seed,
    )


@router.get("/pins/{pin_id}", response_model=PinDetail)
def get_pin(pin_id: int, conn: DB, user: CurrentUser) -> PinDetail:
    purge_empty_pins(conn)
    row = _fetch(conn, pin_id)
    viewer_id = user["id"] if user else None
    viewer_admin = bool(user and user["is_admin"])
    if (
        row is None
        or (row["suspended"] and row["user_id"] != viewer_id and not viewer_admin)
        or (row["private"] and row["user_id"] != viewer_id and not viewer_admin)
    ):
        raise HTTPException(status_code=404, detail="Pin not found")
    return detail(row, viewer_id, viewer_admin)


@router.get("/tags", response_model=list[TagCount])
def list_tags(
    conn: DB,
    user: CurrentUser,
    north: float | None = Query(None, ge=-90, le=90),
    south: float | None = Query(None, ge=-90, le=90),
    east: float | None = Query(None, ge=-180, le=180),
    west: float | None = Query(None, ge=-180, le=180),
    zoom: int | None = Query(None, ge=0, le=22),
    limit: int = Query(20, ge=1, le=100),
) -> list[TagCount]:
    """Tag counts, optionally scoped to the pins a viewport could show.

    With bounds, this is the filter list for the current map: it counts the
    candidate pins before the 40-pin display sample, so a tag offered here has
    at least one pin reachable by selecting it. Without bounds it is the
    global popularity list the editor's tag picker uses.
    """
    purge_empty_pins(conn)

    bounds = (north, south, east, west)
    if any(value is not None for value in bounds) and not all(
        value is not None for value in bounds
    ):
        raise HTTPException(status_code=400, detail="Supply all four bounds or none")
    if north is not None and south is not None and south > north:
        raise HTTPException(status_code=400, detail="south must not exceed north")
    if west is not None and east is not None and west > east:
        raise HTTPException(status_code=400, detail="west must not exceed east")

    viewer_id = user["id"] if user else None
    viewer_admin = bool(user and user["is_admin"])
    where: list[str] = []
    params: list[float | int] = []
    if viewer_admin:
        pass
    elif viewer_id:
        where.append("(p.suspended = 0 OR p.user_id = ?)")
        params.append(viewer_id)
        where.append("(p.private = 0 OR p.user_id = ?)")
        params.append(viewer_id)
    else:
        where.append("p.suspended = 0")
        where.append("p.private = 0")
    if north is not None:
        where.append("p.latitude BETWEEN ? AND ?")
        params.extend([south, north])
        where.append("p.longitude BETWEEN ? AND ?")
        params.extend([west, east])
    if zoom is not None:
        where.append("p.zoom >= ?")
        params.append(max(0, zoom - settings.zoom_window))

    params.append(limit)
    rows = conn.execute(
        f"""
        SELECT t.name, count(*) AS count
          FROM tags t
          JOIN pin_tags pt ON pt.tag_id = t.id
          JOIN pins p ON p.id = pt.pin_id
         WHERE {' AND '.join(where)}
         GROUP BY t.id
         ORDER BY count DESC, t.name ASC
         LIMIT ?
        """,
        params,
    ).fetchall()
    return [TagCount(name=row["name"], count=row["count"]) for row in rows]


def prepare_pin(payload: PinCreate) -> tuple[str, list[str], str]:
    """Validate a create payload and return the stored story, tags and lang."""
    rows = (
        [row.model_dump(exclude_none=True) for row in payload.rows]
        if payload.rows is not None
        else None
    )
    stored = _stored_story(rows, payload.story, payload.story_format)
    _validate_pin(
        payload.latitude, payload.longitude, payload.zoom,
        payload.title, stored, "markdown",
    )
    tags = _clean_tags(payload.tags)
    if not tags:
        raise HTTPException(status_code=400, detail="At least one tag is required")
    lang = (payload.lang or "en").strip().lower()[:16]
    return stored, tags, lang


def insert_prepared_pin(
    conn: sqlite3.Connection,
    user_id: int,
    payload: PinCreate,
    stored: str,
    tags: list[str],
    lang: str,
) -> int:
    """Insert the pin and its tags without committing, so callers choose the transaction."""
    cursor = conn.execute(
        """
        INSERT INTO pins
            (user_id, lang, latitude, longitude, zoom, title, source, sources,
             story, story_format, private, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
        """,
        (
            user_id, lang, payload.latitude, payload.longitude, payload.zoom,
            payload.title.strip(), payload.source or "", sources_json(payload.sources),
            stored, "markdown", 1 if payload.private else 0,
        ),
    )
    pin_id = cursor.lastrowid
    _set_tags(conn, pin_id, tags)
    return pin_id


def _metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance; small enough for a local duplicate check."""
    radius = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * radius * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def nearby_pins(
    conn: sqlite3.Connection, latitude: float, longitude: float, radius_m: float
) -> list[tuple[float, sqlite3.Row]]:
    """Pins within a narrow bounding box, with their exact distances."""
    lat_delta = radius_m / 111320.0
    lng_delta = radius_m / (111320.0 * max(0.01, math.cos(math.radians(latitude))))
    rows = conn.execute(
        f"{PIN_SELECT} WHERE p.latitude BETWEEN ? AND ? AND p.longitude BETWEEN ? AND ?",
        (
            latitude - lat_delta, latitude + lat_delta,
            longitude - lng_delta, longitude + lng_delta,
        ),
    ).fetchall()
    found: list[tuple[float, sqlite3.Row]] = []
    for row in rows:
        distance = _metres(latitude, longitude, row["latitude"], row["longitude"])
        if distance <= radius_m:
            found.append((distance, row))
    found.sort(key=lambda item: item[0])
    return found


def _same_pin(
    row: sqlite3.Row,
    payload: PinCreate,
    stored: str,
    tags: list[str],
    lang: str,
) -> bool:
    return (
        row["title"].strip() == payload.title.strip()
        and row["story"] == stored
        and row_tags(row) == sorted(tags)
        and row["zoom"] == payload.zoom
        and row["lang"] == lang
        and (row["source"] or "") == (payload.source or "")
        and row_sources(row) == payload.sources
        and bool(row["private"]) == bool(payload.private)
    )


def inspect_collision(
    conn: sqlite3.Connection,
    user_id: int,
    payload: PinCreate,
    stored: str,
    tags: list[str],
    lang: str,
) -> tuple[sqlite3.Row | None, sqlite3.Row | None, list[sqlite3.Row]]:
    """Find an exact retry, a visible conflict, and hidden collisions.

    The caller decides whether to write. Keeping the query separate lets the
    preview endpoint return the same verdict without creating a pin or a
    conflict row.
    """
    found = nearby_pins(conn, payload.latitude, payload.longitude, settings.pin_collision_m)
    own = [row for _, row in found if row["user_id"] == user_id]
    other_public = [
        row for _, row in found
        if row["user_id"] != user_id
        and not row["private"] and not row["suspended"]
    ]
    other_hidden = [
        row for _, row in found
        if row["user_id"] != user_id
        and (row["private"] or row["suspended"])
    ]
    exact = next((row for row in own if _same_pin(row, payload, stored, tags, lang)), None)
    conflicting = own[0] if own else (other_public[0] if other_public else None)
    if exact is not None:
        conflicting = None
    return exact, conflicting, other_hidden


def conflict_body(conflicting: sqlite3.Row, same_owner: bool, conflict_id: int | None = None) -> dict:
    message = (
        "A pin you own already exists at this place with different details."
        if same_owner
        else "A public pin already exists near this place; the attempt has been flagged for review."
    )
    body: dict = {"code": "location_conflict", "message": message}
    if conflict_id is not None:
        body["conflict_id"] = conflict_id
    if same_owner:
        body["existing_pin_id"] = conflicting["id"]
    return body


def conflict_row(
    conn: sqlite3.Connection,
    principal,
    payload: PinCreate,
    existing: sqlite3.Row | None,
    same_owner: bool,
    reason: str = "location_conflict",
) -> int:
    candidate = json.dumps(payload.model_dump(exclude_none=True), ensure_ascii=False)
    cursor = conn.execute(
        """
        INSERT INTO pin_conflicts
            (user_id, token_id, latitude, longitude, existing_pin_id,
             existing_owner_id, same_owner, reason, candidate_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            principal.user["id"], principal.token_id,
            payload.latitude, payload.longitude,
            existing["id"] if existing else None,
            existing["user_id"] if existing else None,
            1 if same_owner else 0,
            reason,
            candidate[:50000],
        ),
    )
    return cursor.lastrowid


def audit_create(
    conn: sqlite3.Connection,
    principal: ApiPrincipal,
    pin_id: int | None,
    outcome: str,
) -> None:
    conn.execute(
        """
        INSERT INTO api_audit (user_id, token_id, action, pin_id, outcome)
        VALUES (?, ?, 'create_pin', ?, ?)
        """,
        (principal.user["id"], principal.token_id, pin_id, outcome),
    )


def create_pin_for_api(
    conn: sqlite3.Connection,
    principal: ApiPrincipal,
    payload: PinCreate,
    response: Response,
) -> PinDetail:
    """Create one pin from a Bearer token, with a same-place guard.

    The check and the insert are one `BEGIN IMMEDIATE` transaction, so two
    concurrent requests cannot both pass the check. A collision with another
    owner's public pin is recorded for an administrator but never reveals the
    other pin's details. A collision with another owner's private or suspended
    pin is invisible to this caller and is not a conflict.
    """
    stored, tags, lang = prepare_pin(payload)
    conn.execute("BEGIN IMMEDIATE")
    exact, conflicting, other_hidden = inspect_collision(
        conn, principal.user["id"], payload, stored, tags, lang
    )
    if exact is not None:
        audit_create(conn, principal, exact["id"], "duplicate")
        conn.commit()
        response.status_code = 200
        return detail(exact, principal.user["id"], bool(principal.user["is_admin"]))

    if conflicting is not None:
        same_owner = conflicting["user_id"] == principal.user["id"]
        conflict_id = conflict_row(conn, principal, payload, conflicting, same_owner)
        audit_create(conn, principal, conflicting["id"], "location_conflict")
        conn.commit()
        raise HTTPException(
            status_code=409,
            detail=conflict_body(conflicting, same_owner, conflict_id),
        )

    pin_id = insert_prepared_pin(
        conn, principal.user["id"], payload, stored, tags, lang
    )
    if other_hidden:
        # The caller must not learn that a private pin is here. Record the
        # collision for the administrator, but let the public pin exist.
        conflict_row(
            conn, principal, payload, other_hidden[0], False,
            reason="private_collision",
        )
    audit_create(
        conn, principal, pin_id,
        "created_over_private" if other_hidden else "created",
    )
    conn.commit()
    response.headers["Location"] = f"/v1/pins/{pin_id}"
    return detail(
        _fetch(conn, pin_id), principal.user["id"], bool(principal.user["is_admin"])
    )


def preview_pin_for_api(
    conn: sqlite3.Connection,
    principal: ApiPrincipal,
    payload: PinCreate,
) -> PinPreview:
    """Validate a create and describe the collision verdict without writing."""
    stored, tags, lang = prepare_pin(payload)
    exact, conflicting, _hidden = inspect_collision(
        conn, principal.user["id"], payload, stored, tags, lang
    )
    if exact is not None:
        return PinPreview(
            dry_run=True,
            valid=True,
            duplicate=True,
            existing_pin_id=exact["id"],
            pin=payload,
        )
    if conflicting is not None:
        same_owner = conflicting["user_id"] == principal.user["id"]
        raise HTTPException(
            status_code=409,
            detail=conflict_body(conflicting, same_owner),
        )
    return PinPreview(dry_run=True, valid=True, pin=payload)


@router.post("/pins", response_model=PinDetail, status_code=201)
def create_pin(payload: PinCreate, conn: DB, user: User) -> PinDetail:
    stored, tags, lang = prepare_pin(payload)
    pin_id = insert_prepared_pin(conn, user["id"], payload, stored, tags, lang)
    conn.commit()
    return detail(
        _fetch(conn, pin_id), user["id"], bool(user["is_admin"])
    )


@router.patch("/pins/{pin_id}", response_model=PinDetail)
def update_pin(
    pin_id: int,
    payload: PinUpdate,
    conn: DB,
    user: User,
    allow_admin: bool = True,
) -> PinDetail:
    row = _own(
        conn, pin_id, user["id"],
        is_admin=allow_admin and bool(user["is_admin"]),
    )
    data = payload.model_dump(exclude_unset=True)

    latitude = data.get("latitude", row["latitude"])
    longitude = data.get("longitude", row["longitude"])
    zoom = data.get("zoom", row["zoom"])
    title = data.get("title", row["title"])
    source = data.get("source", row["source"]) or ""
    sources = data["sources"] if "sources" in data else row_sources(row)
    story_format = data.get("story_format") or "markdown"
    rows = data.pop("rows", None)
    story = row["story"]
    if rows is not None or "story" in data:
        story = _stored_story(rows, data.get("story") or "", story_format)
    _validate_pin(latitude, longitude, zoom, title, story, "markdown")
    if "tags" in data:
        data["tags"] = _clean_tags(data["tags"])
        if not data["tags"]:
            raise HTTPException(status_code=400, detail="At least one tag is required")

    conn.execute(
        """
        UPDATE pins
           SET latitude = ?, longitude = ?, zoom = ?, title = ?, source = ?,
               sources = ?, story = ?, story_format = ?, private = ?,
               updated_at = datetime('now')
         WHERE id = ?
        """,
        (
            latitude, longitude, zoom, title.strip(), source, sources_json(sources),
            story, "markdown",
            1 if data.get("private", bool(row["private"])) else 0, pin_id,
        ),
    )
    if "tags" in data:
        _set_tags(conn, pin_id, data["tags"])
    conn.commit()
    return detail(
        _fetch(conn, pin_id), user["id"], bool(user["is_admin"])
    )


@router.post("/pins/{pin_id}/update", response_model=PinDetail)
def update_pin_post(pin_id: int, payload: PinUpdate, conn: DB, user: User) -> PinDetail:
    """POST alias for the browser runtime, which has no `rest patch`."""
    return update_pin(pin_id, payload, conn, user)


@router.delete("/pins/{pin_id}", status_code=204)
def delete_pin(pin_id: int, conn: DB, user: User) -> Response:
    _delete_pin(conn, pin_id, user)
    return Response(status_code=204)


@router.post("/pins/{pin_id}/delete", response_model=Ok)
def delete_pin_post(pin_id: int, conn: DB, user: User) -> Ok:
    """POST alias for the browser runtime, which has no `rest delete`."""
    _delete_pin(conn, pin_id, user)
    return Ok(message="Pin deleted")
