"""Insert the country pins from api/seed/countries.json.

    cd api && .venv/bin/python tools/import_countries.py

The pins are owned by the first user with `is_admin = 1`. The script is
idempotent: a country whose title already exists is brought up to date with
its `source` attribution rather than inserted twice, so it can be run again
after the seed grows or after an older database is deployed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import country_sources  # noqa: E402
from app import db  # noqa: E402
from app import story as story_lib  # noqa: E402


def tag_country(conn, pin_id: int) -> None:
    conn.execute("INSERT OR IGNORE INTO tags (name) VALUES ('country')")
    tag_id = conn.execute("SELECT id FROM tags WHERE name = 'country'").fetchone()["id"]
    conn.execute(
        "INSERT OR IGNORE INTO pin_tags (pin_id, tag_id) VALUES (?, ?)",
        (pin_id, tag_id),
    )


def apply_country_source(conn, pin_id: int, country: dict) -> bool:
    """Give an existing country pin its source text and named source links.

    Both fields are refreshed to the per-country values and any old Sources
    or Wikipedia row is removed. Returns whether anything was written.
    """
    row = conn.execute(
        "SELECT story, story_format, source, sources FROM pins WHERE id = ?", (pin_id,)
    ).fetchone()
    if row is None:
        return False
    try:
        stored_sources = json.loads(row["sources"] or "[]")
    except (TypeError, ValueError):
        stored_sources = []

    story, source, sources, changed = country_sources.upgrade_country(
        row["story"], row["story_format"], row["source"], stored_sources, country
    )
    if not changed:
        return False
    conn.execute(
        "UPDATE pins SET story = ?, story_format = 'markdown', source = ?,"
        " sources = ? WHERE id = ?",
        (
            story,
            source,
            json.dumps(sources, separators=(",", ":")) if sources else "[]",
            pin_id,
        ),
    )
    return True


def main() -> int:
    data = json.loads((ROOT / "seed" / "countries.json").read_text(encoding="utf-8"))
    added = updated = skipped = 0
    with db.connect() as conn:
        admin = conn.execute(
            "SELECT id, email, name FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1"
        ).fetchone()
        if admin is None:
            print(
                "No admin user: create one and set users.is_admin = 1 before importing.",
                file=sys.stderr,
            )
            return 1

        for country in data["countries"]:
            exists = conn.execute(
                "SELECT id FROM pins WHERE title = ?", (country["title"],)
            ).fetchone()
            if exists:
                tag_country(conn, exists["id"])
                if apply_country_source(conn, exists["id"], country):
                    updated += 1
                else:
                    skipped += 1
                continue
            cursor = conn.execute(
                """
                INSERT INTO pins
                    (user_id, latitude, longitude, zoom, title, source, sources,
                     story, story_format, private)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'markdown', 0)
                """,
                (
                    admin["id"],
                    country["latitude"],
                    country["longitude"],
                    country["zoom"],
                    country["title"],
                    country.get("source") or country_sources.source_text(
                        country.get("wikipedia", "")
                    ),
                    json.dumps(
                        country.get("sources")
                        or country_sources.source_list(country.get("wikipedia", "")),
                        separators=(",", ":"),
                    ),
                    story_lib.wrap(country["rows"]),
                ),
            )
            tag_country(conn, cursor.lastrowid)
            added += 1
        conn.commit()

    print(
        f"{added} added, {updated} updated, {skipped} already current, "
        f"owner {admin['email']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
