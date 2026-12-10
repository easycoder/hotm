"""Insert the country pins from api/seed/countries.json.

    cd api && .venv/bin/python tools/import_countries.py

The pins are owned by the first user with `is_admin = 1`. The script is
idempotent: a country whose title already exists is skipped, so it can be run
again after the seed grows.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app import story as story_lib  # noqa: E402


def main() -> int:
    data = json.loads((ROOT / "seed" / "countries.json").read_text(encoding="utf-8"))
    added = skipped = 0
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
                "SELECT 1 FROM pins WHERE title = ?", (country["title"],)
            ).fetchone()
            if exists:
                skipped += 1
                continue
            conn.execute(
                """
                INSERT INTO pins
                    (user_id, latitude, longitude, zoom, title, story,
                     story_format, private)
                VALUES (?, ?, ?, ?, ?, ?, 'markdown', 0)
                """,
                (
                    admin["id"],
                    country["latitude"],
                    country["longitude"],
                    country["zoom"],
                    country["title"],
                    story_lib.wrap(country["rows"]),
                ),
            )
            added += 1
        conn.commit()

    print(f"{added} added, {skipped} already present, owner {admin['email']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
