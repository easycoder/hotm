"""SQLite access and the one-off imports from the 2019 archive.

The database is deliberately plain sqlite3 rather than an ORM: the schema is
small, the queries are spatial boxes, and the seeds need to copy the archive's
ids and timestamps without fighting an abstraction.
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from . import country_sources
from . import story as story_lib
from .config import settings

SCHEMA = Path(__file__).with_name("schema.sql")


def connect() -> sqlite3.Connection:
    # FastAPI may run the dependency and the endpoint in different worker
    # threads; each request still owns its own connection, so disabling the
    # thread check is safe here and keeps sync and async routes alike working.
    conn = sqlite3.connect(settings.db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db() -> None:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        _migrate(conn)
        if conn.execute("SELECT count(*) FROM pins").fetchone()[0] == 0:
            seed_legacy(conn)
        seed_private(conn)
        _ensure_usernames(conn)
        _tag_pins(conn)
        _tag_street_once(conn)
        _upgrade_country_sources(conn)


def _migrate(conn: sqlite3.Connection) -> None:
    """Bring a database created by an older release up to date.

    SQLite's `CREATE TABLE IF NOT EXISTS` does not add columns, so every column
    added after the first release is added explicitly here. A fresh database
    already has them and each check is a no-op.
    """
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
    if "email_verified" not in columns:
        conn.execute(
            "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0"
        )
    if "is_admin" not in columns:
        conn.execute(
            "ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0"
        )
    if "lang" not in columns:
        conn.execute("ALTER TABLE users ADD COLUMN lang TEXT NOT NULL DEFAULT 'en'")
    if "username" not in columns:
        conn.execute(
            "ALTER TABLE users ADD COLUMN username TEXT NOT NULL DEFAULT ''"
            " COLLATE NOCASE"
        )
    pin_columns = {row["name"] for row in conn.execute("PRAGMA table_info(pins)")}
    if "lang" not in pin_columns:
        conn.execute("ALTER TABLE pins ADD COLUMN lang TEXT NOT NULL DEFAULT 'en'")
    message_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(messages)")
    }
    if "sender_id" not in message_columns:
        conn.execute("ALTER TABLE messages ADD COLUMN sender_id INTEGER")
    if "sender_name" not in message_columns:
        conn.execute(
            "ALTER TABLE messages ADD COLUMN sender_name TEXT NOT NULL DEFAULT ''"
        )
    if "sender_email" not in message_columns:
        conn.execute(
            "ALTER TABLE messages ADD COLUMN sender_email TEXT NOT NULL DEFAULT ''"
        )
    if "to_user_id" not in message_columns:
        conn.execute("ALTER TABLE messages ADD COLUMN to_user_id INTEGER")
    if "read_at" not in message_columns:
        conn.execute("ALTER TABLE messages ADD COLUMN read_at TEXT")
    if "thread_id" not in message_columns:
        conn.execute("ALTER TABLE messages ADD COLUMN thread_id INTEGER")
    pin_columns = [row["name"] for row in conn.execute("PRAGMA table_info(pins)")]
    if "source" not in pin_columns:
        conn.execute("ALTER TABLE pins ADD COLUMN source TEXT NOT NULL DEFAULT ''")
    if "sources" not in pin_columns:
        conn.execute('ALTER TABLE pins ADD COLUMN sources TEXT NOT NULL DEFAULT \'[]\'')
    if "origin" not in pin_columns:
        conn.execute(
            "ALTER TABLE pins ADD COLUMN origin TEXT NOT NULL DEFAULT 'ui'"
        )
    # A short-lived `api` boolean may exist in a development database. Preserve
    # its one distinction before dropping it; `origin` carries future values too.
    if "api" in pin_columns:
        conn.execute(
            "UPDATE pins SET origin ="
            " CASE WHEN api = 1 THEN 'api' ELSE 'ui' END"
        )
        try:
            conn.execute("ALTER TABLE pins DROP COLUMN api")
        except sqlite3.OperationalError:
            pass
    if "suspended" not in pin_columns:
        conn.execute(
            "ALTER TABLE pins ADD COLUMN suspended INTEGER NOT NULL DEFAULT 0"
            " CHECK (suspended IN (0, 1))"
        )
    conn.execute(
        "UPDATE messages SET thread_id = id"
        " WHERE to_user_id IS NOT NULL AND thread_id IS NULL"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_to_user"
        " ON messages (to_user_id, read_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_thread"
        " ON messages (thread_id, id)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS reports (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            pin_id           INTEGER REFERENCES pins(id) ON DELETE SET NULL,
            pin_title        TEXT    NOT NULL DEFAULT '',
            owner_id         INTEGER REFERENCES users(id) ON DELETE SET NULL,
            reporter_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            reason           TEXT    NOT NULL,
            status            TEXT    NOT NULL DEFAULT 'open'
                             CHECK (status IN ('open', 'pending', 'upheld', 'dismissed')),
            pin_was_private  INTEGER NOT NULL DEFAULT 0
                             CHECK (pin_was_private IN (0, 1)),
            pin_was_suspended INTEGER NOT NULL DEFAULT 0
                             CHECK (pin_was_suspended IN (0, 1)),
            created_at       TEXT    NOT NULL DEFAULT (datetime('now')),
            resolved_at      TEXT,
            admin_id         INTEGER REFERENCES users(id) ON DELETE SET NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_created"
        " ON reports (created_at)"
    )
    report_columns = [
        row["name"] for row in conn.execute("PRAGMA table_info(reports)")
    ]
    if "pin_was_suspended" not in report_columns:
        conn.execute(
            "ALTER TABLE reports ADD COLUMN pin_was_suspended INTEGER"
            " NOT NULL DEFAULT 0"
        )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_status"
        " ON reports (status)"
    )
    _convert_stories(conn)


def _username_base(name: str, email: str, user_id: int) -> str:
    """A readable, ASCII username seed for accounts that predate usernames."""
    source = (name or "").strip() or (email or "").split("@")[0]
    source = unicodedata.normalize("NFKD", source)
    source = source.encode("ascii", "ignore").decode("ascii").lower()
    source = re.sub(r"[^a-z0-9_-]+", "", source).strip("_-")
    if len(source) < 3:
        source = f"user{user_id}"
    return source[:24]


def _ensure_usernames(conn: sqlite3.Connection) -> None:
    """Give every existing account a unique username and enforce uniqueness.

    The archive's users predate usernames, and their display names are not
    unique. Each gets a slug of the name (or the email's local part), with a
    numeric suffix when the slug is taken. The unique index is created only
    after the backfill, so no empty usernames collide during the migration.
    """
    rows = conn.execute(
        "SELECT id, name, email, username FROM users ORDER BY id"
    ).fetchall()
    taken = {row["username"].lower() for row in rows if row["username"]}
    for row in rows:
        if row["username"]:
            continue
        base = _username_base(row["name"], row["email"], row["id"])
        candidate = base
        suffix = 2
        while candidate.lower() in taken:
            ending = str(suffix)
            candidate = base[: 24 - len(ending)] + ending
            suffix += 1
        conn.execute(
            "UPDATE users SET username = ? WHERE id = ?", (candidate, row["id"])
        )
        taken.add(candidate.lower())
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username"
        " ON users (username COLLATE NOCASE)"
    )
    conn.commit()


def _convert_stories(conn: sqlite3.Connection) -> None:
    """Bring any story written before version 3 into the row editor's shapes.

    Version 2 stored whole paragraphs as text rows; version 3 splits those at
    blank lines and lifts standalone images out, so every pin opens in the
    editor as a list of blocks rather than one wall of Markdown. The check is
    idempotent — an envelope already at version 3 is left alone — so this can
    run on every start. The archive's original HTML remains in
    `api/seed/legacy.json`.
    """
    rows = conn.execute(
        "SELECT id, story, story_format FROM pins"
        " WHERE trim(coalesce(story, '')) <> ''"
    ).fetchall()
    for row in rows:
        envelope = story_lib.parse_envelope(row["story"])
        if envelope and envelope.get("version") == story_lib.VERSION:
            continue
        parsed = story_lib.parse(row["story"])
        if parsed is None:
            parsed = story_lib.rows_of(row["story"], row["story_format"])
        conn.execute(
            "UPDATE pins SET story = ?, story_format = 'markdown' WHERE id = ?",
            (story_lib.wrap(story_lib.split_text_rows(parsed)), row["id"]),
        )


def _add_tag(conn: sqlite3.Connection, pin_id: int, name: str) -> None:
    conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
    tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]
    conn.execute(
        "INSERT OR IGNORE INTO pin_tags (pin_id, tag_id) VALUES (?, ?)",
        (pin_id, tag_id),
    )


def _title_key(value: str) -> str:
    """A title without its flag emoji or punctuation, for country matching."""
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _tag_pins(conn: sqlite3.Connection) -> None:
    """Give every pin a tag, and country pins the canonical `country` tag.

    A pin with no tags can never match a tag filter, which makes it effectively
    private. Country pins are recognised by title from the country seed, with
    or without the flag emoji, so the archive's "Italy" and the imported
    "Italy 🇮🇹" are treated alike. Any other untagged pin falls back to
    `story`. Idempotent.
    """
    seed = Path(__file__).resolve().parent.parent / "seed" / "countries.json"
    if seed.exists():
        data = json.loads(seed.read_text(encoding="utf-8"))
        keys = {
            _title_key(country["title"])
            for country in data.get("countries", [])
            if country.get("title")
        }
        if keys:
            for row in conn.execute("SELECT id, title FROM pins"):
                if _title_key(row["title"]) in keys:
                    _add_tag(conn, row["id"], "country")
    rows = conn.execute(
        "SELECT p.id FROM pins p WHERE NOT EXISTS"
        " (SELECT 1 FROM pin_tags pt WHERE pt.pin_id = p.id)"
    ).fetchall()
    for row in rows:
        _add_tag(conn, row["id"], "story")


def _tag_street_once(conn: sqlite3.Connection) -> None:
    """Give every non-country pin the broad `street` tag, once.

    This is a one-off grouping so the first filters can find the archive's
    ordinary pins. A pin already holding five tags loses its most recently
    added one, keeping the cap; the tag is reported by the importer, not here.
    The `meta` marker stops future pins being tagged automatically.
    """
    if conn.execute(
        "SELECT 1 FROM meta WHERE key = 'tags_street_v1'"
    ).fetchone():
        return
    rows = conn.execute(
        """
        SELECT p.id FROM pins p
         WHERE NOT EXISTS (
               SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id
                WHERE pt.pin_id = p.id AND t.name = 'country')
        """
    ).fetchall()
    for row in rows:
        count = conn.execute(
            "SELECT count(*) FROM pin_tags WHERE pin_id = ?", (row["id"],)
        ).fetchone()[0]
        if count >= 5:
            last = conn.execute(
                "SELECT tag_id FROM pin_tags WHERE pin_id = ?"
                " ORDER BY rowid DESC LIMIT 1",
                (row["id"],),
            ).fetchone()
            if last:
                conn.execute(
                    "DELETE FROM pin_tags WHERE pin_id = ? AND tag_id = ?",
                    (row["id"], last["tag_id"]),
                )
        _add_tag(conn, row["id"], "street")
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES ('tags_street_v1', datetime('now'))"
    )


def _upgrade_country_sources(conn: sqlite3.Connection) -> None:
    """Move country attribution from the story row into the pin's source fields.

    The first release added `pins.source` and a visible Sources row. The row is
    now redundant because the browser renders clickable links from `sources`,
    so this pass removes that row (and the older standalone Wikipedia link),
    and puts the per-country text and link list on the pin. It runs once,
    recorded in `meta`, and is idempotent by inspection too.
    """
    if conn.execute(
        "SELECT 1 FROM meta WHERE key = 'country_sources_v3'"
    ).fetchone():
        return
    seed = Path(__file__).resolve().parent.parent / "seed" / "countries.json"
    if not seed.exists():
        return
    data = json.loads(seed.read_text(encoding="utf-8"))
    by_title = {
        country["title"]: country
        for country in data.get("countries", [])
        if country.get("title")
    }
    if not by_title:
        return

    # Exact titles only: the archive also has ordinary pins called "France"
    # and "Italy", and they are stories about a place, not the country pin.
    for row in conn.execute(
        "SELECT id, title, story, story_format, source, sources FROM pins"
    ):
        country = by_title.get(row["title"])
        if country is None:
            continue
        try:
            stored_sources = json.loads(row["sources"] or "[]")
        except (TypeError, ValueError):
            stored_sources = []
        story, source, sources, changed = country_sources.upgrade_country(
            row["story"], row["story_format"], row["source"], stored_sources, country
        )
        if changed:
            conn.execute(
                "UPDATE pins SET story = ?, story_format = 'markdown',"
                " source = ?, sources = ? WHERE id = ?",
                (
                    story,
                    source,
                    json.dumps(sources, separators=(",", ":")) if sources else "[]",
                    row["id"],
                ),
            )
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value)"
        " VALUES ('country_sources_v3', datetime('now'))"
    )
    conn.commit()


def _iso(timestamp: int | None) -> str:
    if not timestamp:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="seconds")


def _seed_users(conn: sqlite3.Connection, users: list[dict]) -> dict[str, int]:
    ids: dict[str, int] = {}
    for user in users:
        email = user["email"].strip().lower()
        conn.execute(
            "INSERT OR IGNORE INTO users (email, name) VALUES (?, ?)",
            (email, user["name"].strip()),
        )
        row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        ids[email] = row["id"]
    return ids


def _seed_pin(conn: sqlite3.Connection, user_id: int, pin: dict) -> None:
    if conn.execute("SELECT 1 FROM pins WHERE legacy_id = ?", (pin["legacy_id"],)).fetchone():
        return

    rows = story_lib.split_text_rows(
        story_lib.rows_of(pin["story"], pin.get("story_format", "html"))
    )
    stored = story_lib.wrap(rows)
    cursor = conn.execute(
        """
        INSERT INTO pins
            (user_id, latitude, longitude, zoom, title, story,
             story_format, private, legacy_id, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            pin["latitude"],
            pin["longitude"],
            pin["zoom"],
            pin["title"],
            stored,
            "markdown",
            1 if pin.get("private") else 0,
            pin["legacy_id"],
            _iso(pin.get("created_at")),
            _iso(pin.get("created_at")),
        ),
    )
    pin_id = cursor.lastrowid

    for name in dict.fromkeys(t.strip().lower() for t in pin.get("tags", []) if t.strip()):
        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]
        conn.execute(
            "INSERT OR IGNORE INTO pin_tags (pin_id, tag_id) VALUES (?, ?)",
            (pin_id, tag_id),
        )


def _import_file(conn: sqlite3.Connection, path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    user_ids = _seed_users(conn, data.get("users", []))
    for pin in data.get("pins", []):
        user_id = user_ids.get(pin["email"].strip().lower())
        if user_id is not None:
            _seed_pin(conn, user_id, pin)
    conn.commit()


def seed_legacy(conn: sqlite3.Connection) -> None:
    """Copy api/seed/legacy.json into an empty database.

    Legacy accounts have no password hash: they are attribution only, and
    cannot be logged into until somebody registers with the same address and
    verifies it. That claim is what attaches the old pins to the new account.
    """
    if settings.seed_path.exists():
        _import_file(conn, settings.seed_path)


def seed_private(conn: sqlite3.Connection) -> None:
    """Import the archive's private pin once, if the local-only seed exists.

    The public repository does not carry this file or its photographs. When it
    is present locally it is imported once and recorded in `meta`, so deleting
    the pin in the app does not bring it back on the next restart.
    """
    imported = conn.execute(
        "SELECT value FROM meta WHERE key = 'private_seed_imported'"
    ).fetchone()
    if imported:
        return
    if not settings.private_seed_path.exists():
        return

    _import_file(conn, settings.private_seed_path)
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES ('private_seed_imported', ?)",
        (datetime.now(timezone.utc).isoformat(timespec="seconds"),),
    )
    conn.commit()
