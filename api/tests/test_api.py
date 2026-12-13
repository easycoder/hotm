"""API tests for the accounts and writing milestone.

The database and mail log are created in a temporary directory before
`app.main` is imported, because configuration is read once at import time.
The private archive seed is pointed at a nonexistent file so the tests depend
only on the public seed.
"""
from __future__ import annotations

import base64
import json
import os
import re
import tempfile
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="hotm-test-"))
os.environ["HOTM_DB"] = str(TMP / "test.db")
os.environ["HOTM_PUBLIC_API_URL"] = "https://api.example.test"
os.environ["HOTM_UI_ORIGIN"] = "http://localhost:8080"
os.environ["HOTM_UI_URL"] = "https://example.test"
os.environ["HOTM_MAIL_LOG"] = str(TMP / "mail.log")
os.environ["HOTM_SMTP_HOST"] = ""
os.environ["HOTM_ADMIN_ALERT_EMAIL"] = "admin@example.test"
os.environ["HOTM_PRIVATE_SEED"] = str(TMP / "no-private-seed.json")
os.environ["HOTM_EMPTY_PIN_DAYS"] = "36500"

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, db, messages, security, usage  # noqa: E402
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clear_rate_limits():
    auth._attempts.clear()
    messages._attempts.clear()


def pin_id(title: str) -> int:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id FROM pins WHERE title = ? AND private = 0", (title,)
        ).fetchone()
    assert row is not None, f"seed has no public pin called {title}"
    return row["id"]


def last_token(kind: str) -> str:
    text = (TMP / "mail.log").read_text(encoding="utf-8")
    block = text.rsplit("=== ", 1)[-1]
    match = re.search(rf"\?{kind}=([A-Za-z0-9_\-]+)", block)
    assert match is not None, f"no {kind} link in {block}"
    return match.group(1)


def last_email_token() -> str:
    text = (TMP / "mail.log").read_text(encoding="utf-8")
    block = text.rsplit("=== ", 1)[-1]
    match = re.search(r"\?email=([A-Za-z0-9_\-]+)", block)
    assert match is not None, f"no email link in {block}"
    return match.group(1)


def register(
    client, email: str, password: str = "correct horse battery", username: str | None = None
) -> None:
    username = username or re.sub(r"[^a-z0-9_]", "", email.split("@")[0].lower())[:24]
    response = client.post(
        "/auth/register",
        json={
            "email": email,
            "name": "Test Person",
            "username": username,
            "password": password,
        },
    )
    assert response.status_code == 200, response.text
    response = client.post("/auth/verify", json={"token": last_token("verify")})
    assert response.status_code == 200, response.text


def login(client, email: str, password: str = "correct horse battery") -> None:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text


def test_health_reports_the_seeded_pins(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["pins"] == 72


def test_pins_are_limited_and_ordered_by_zoom(client):
    response = client.get(
        "/pins",
        params={"north": 60, "south": 35, "west": -10, "east": 20, "zoom": 6, "limit": 5},
    )
    assert response.status_code == 200
    body = response.json()
    pins = body["pins"]
    assert len(pins) == 5
    assert pins[0]["zoom"] == 6
    assert all(pin["private"] is False for pin in pins)
    assert body["has_more"] is True
    assert body["total"] > len(pins)
    assert body["limit"] == 5
    assert body["seed"]


def test_bounds_must_be_complete(client):
    response = client.get("/pins", params={"north": 60})
    assert response.status_code == 400


def test_private_pin_is_not_readable_anonymously(client):
    with db.connect() as conn:
        user_id = conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
        cursor = conn.execute(
            """
            INSERT INTO pins
                (user_id, latitude, longitude, zoom, title, story, story_format, private)
            VALUES (?, 0, 0, 4, 'A private test pin', 'secret', 'markdown', 1)
            """,
            (user_id,),
        )
        private_id = cursor.lastrowid
    try:
        assert client.get(f"/pins/{private_id}").status_code == 404
    finally:
        with db.connect() as conn:
            conn.execute("DELETE FROM pins WHERE id = ?", (private_id,))


def test_story_is_returned_with_absolute_media(client):
    response = client.get(f"/pins/{pin_id('Leeds')}")
    assert response.status_code == 200
    pin = response.json()
    assert pin["title"] == "Leeds"
    assert pin["author"] == "Tramontana"
    assert "leeds" in pin["tags"]
    assert "https://api.example.test/media/legacy/" in pin["story"]


def test_public_pins_filter_by_zoom_band(client):
    response = client.get(
        "/public/pins", params={"min_zoom": 4, "max_zoom": 5, "limit": 100}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["pins"]

    with db.connect() as conn:
        expected = conn.execute(
            "SELECT count(*) FROM pins"
            " WHERE private = 0 AND suspended = 0 AND zoom >= 4 AND zoom < 5"
        ).fetchone()[0]
        expected_titles = [
            row["title"]
            for row in conn.execute(
                "SELECT title FROM pins"
                " WHERE private = 0 AND suspended = 0 AND zoom >= 4 AND zoom < 5"
                " ORDER BY zoom ASC, title COLLATE NOCASE ASC, id ASC"
            )
        ]
        levels = {
            row["id"]: row["zoom"]
            for row in conn.execute("SELECT id, zoom FROM pins").fetchall()
        }

    assert body["total"] == expected == len(body["pins"])
    assert [pin["title"] for pin in body["pins"]] == expected_titles
    assert all(levels[pin["id"]] == 4 for pin in body["pins"])
    assert all(set(pin) == {"id", "title"} for pin in body["pins"])


def test_public_pins_filter_by_tags(client):
    response = client.get(
        "/public/pins",
        params={"min_zoom": 9, "max_zoom": 10, "tags": "leeds", "limit": 100},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["pins"]

    with db.connect() as conn:
        tagged = {
            row["id"]
            for row in conn.execute(
                "SELECT p.id FROM pins p"
                " JOIN pin_tags pt ON pt.pin_id = p.id"
                " JOIN tags t ON t.id = pt.tag_id"
                " WHERE t.name = 'leeds'"
            )
        }
    assert {pin["id"] for pin in body["pins"]} <= tagged

    # `leeds` pins are level 9, so the level-4 band must find none of them.
    excluded = client.get(
        "/public/pins",
        params={"min_zoom": 4, "max_zoom": 5, "tags": "leeds"},
    ).json()
    assert excluded == {"pins": [], "total": 0, "offset": 0, "limit": 1000}


def test_public_pins_filter_by_negated_tags(client):
    with db.connect() as conn:
        expected = conn.execute(
            """
            SELECT count(*) FROM pins p
             WHERE p.private = 0 AND p.suspended = 0
               AND NOT EXISTS (
                   SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id
                    WHERE pt.pin_id = p.id AND t.name IN ('leeds')
               )
            """
        ).fetchone()[0]
    body = client.get(
        "/public/pins", params={"tags": "-leeds", "limit": 1000}
    ).json()
    assert body["total"] == expected

    with db.connect() as conn:
        no_leeds_or_city = {
            row["id"]
            for row in conn.execute(
                """
                SELECT p.id FROM pins p
                 WHERE p.private = 0 AND p.suspended = 0
                   AND NOT EXISTS (
                       SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id
                        WHERE pt.pin_id = p.id
                          AND t.name IN ('leeds', 'city')
                   )
                """
            )
        }
    excluded = client.get(
        "/public/pins", params={"tags": "-leeds,-city", "limit": 1000}
    ).json()
    assert {pin["id"] for pin in excluded["pins"]} <= no_leeds_or_city

    # A positive tag combines with any number of negations.
    with db.connect() as conn:
        street_without_leeds = conn.execute(
            """
            SELECT count(*) FROM pins p
             WHERE p.private = 0 AND p.suspended = 0
               AND EXISTS (
                   SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id
                    WHERE pt.pin_id = p.id AND t.name = 'street'
               )
               AND NOT EXISTS (
                   SELECT 1 FROM pin_tags pt JOIN tags t ON t.id = pt.tag_id
                    WHERE pt.pin_id = p.id AND t.name = 'leeds'
               )
            """
        ).fetchone()[0]
    combined = client.get(
        "/public/pins", params={"tags": "street,-leeds", "limit": 1000}
    ).json()
    assert combined["total"] == street_without_leeds

    # Contradictory filters match nothing.
    assert client.get(
        "/public/pins", params={"tags": "leeds,-leeds"}
    ).json()["total"] == 0


def test_public_pins_search_within_a_radius(client):
    leeds = pin_id("Leeds")
    params = {
        "near_lat": 53.7973,
        "near_lng": -1.5497,
        "radius_km": 1,
        "tags": "leeds",
        "limit": 100,
    }
    body = client.get("/public/pins", params=params).json()
    ids = [pin["id"] for pin in body["pins"]]
    assert leeds in ids
    assert body["total"] == len(ids)
    assert all(0 <= pin["distance_m"] <= 1000 for pin in body["pins"])
    # The default order with a centre is nearest first.
    distances = [pin["distance_m"] for pin in body["pins"]]
    assert distances == sorted(distances)

    metres = {
        "near_lat": 53.7973,
        "near_lng": -1.5497,
        "radius_m": 1000,
        "tags": "leeds",
    }
    same = client.get("/public/pins", params=metres).json()
    assert [pin["id"] for pin in same["pins"]] == ids

    # An explicit sort still works on a radius query.
    by_title = client.get(
        "/public/pins", params={**params, "sort": "title"}
    ).json()
    titles = [pin["title"] for pin in by_title["pins"]]
    assert titles == sorted(titles, key=str.casefold)

    tiny = {**metres, "radius_m": 1}
    assert client.get("/public/pins", params=tiny).json()["total"] == 0


def test_public_pins_search_by_date_range(client):
    leeds = pin_id("Leeds")
    band = {"min_zoom": 9, "max_zoom": 10, "tags": "leeds"}
    inside = client.get(
        "/public/pins",
        params={
            **band,
            "created_after": "2019-01-01",
            "created_before": "2020-01-01",
        },
    ).json()
    assert [pin["id"] for pin in inside["pins"]] == [leeds]

    outside = client.get(
        "/public/pins",
        params={**band, "created_after": "2020-01-01"},
    ).json()
    assert outside["total"] == 0

    updated = client.get(
        "/public/pins",
        params={
            **band,
            "updated_after": "2019-01-01",
            "updated_before": "2020-01-01",
        },
    ).json()
    assert [pin["id"] for pin in updated["pins"]] == [leeds]

    assert client.get(
        "/public/pins", params={"created_after": "not-a-date"}
    ).status_code == 400
    assert client.get(
        "/public/pins",
        params={"created_after": "2020-01-01", "created_before": "2019-01-01"},
    ).status_code == 400


def test_public_pins_search_within_bounds(client):
    leeds = pin_id("Leeds")
    body = client.get(
        "/public/pins",
        params={
            "north": 54,
            "south": 53,
            "west": -2,
            "east": -1,
            "tags": "leeds",
            "limit": 100,
        },
    ).json()
    assert leeds in {pin["id"] for pin in body["pins"]}

    far = client.get(
        "/public/pins",
        params={"north": 10, "south": 9, "west": 9, "east": 10, "tags": "leeds"},
    ).json()
    assert far["total"] == 0
    assert client.get("/public/pins", params={"north": 54}).status_code == 400


def test_public_pins_filter_by_story_and_language(client):
    with db.connect() as conn:
        public_ids = {
            row["id"]
            for row in conn.execute(
                "SELECT id FROM pins WHERE private = 0 AND suspended = 0"
            )
        }
        empty_ids = {
            row["id"]
            for row in conn.execute(
                "SELECT id FROM pins"
                " WHERE private = 0 AND suspended = 0"
                " AND trim(coalesce(story, '')) = ''"
            )
        }
    with_story = client.get(
        "/public/pins", params={"has_story": "true", "limit": 1000}
    ).json()
    empty = client.get(
        "/public/pins", params={"has_story": "false", "limit": 1000}
    ).json()
    assert with_story["total"] + empty["total"] == len(public_ids)
    assert not ({pin["id"] for pin in with_story["pins"]} & empty_ids)
    assert {pin["id"] for pin in empty["pins"]} <= empty_ids

    english = client.get(
        "/public/pins", params={"lang": "en", "limit": 1000}
    ).json()
    assert english["total"] > 0
    with db.connect() as conn:
        languages = {
            row["id"]: row["lang"]
            for row in conn.execute("SELECT id, lang FROM pins").fetchall()
        }
    assert all(languages[pin["id"]] == "en" for pin in english["pins"])
    assert client.get(
        "/public/pins", params={"lang": "EN", "limit": 1}
    ).json()["total"] == english["total"]


def test_public_pins_sort_keys_and_paging(client):
    params = {"min_zoom": 4, "max_zoom": 10, "limit": 100, "sort": "zoom,-title"}
    body = client.get("/public/pins", params=params).json()
    with db.connect() as conn:
        expected = [
            row["id"]
            for row in conn.execute(
                """
                SELECT id FROM pins
                 WHERE private = 0 AND suspended = 0 AND zoom >= 4 AND zoom < 10
                 ORDER BY zoom ASC, title COLLATE NOCASE DESC, id ASC
                """
            )
        ]
    assert [pin["id"] for pin in body["pins"]] == expected[:100]

    newest = client.get(
        "/public/pins",
        params={
            "min_zoom": 4,
            "max_zoom": 10,
            "limit": 5,
            "sort": "-created,title",
        },
    ).json()
    with db.connect() as conn:
        expected_newest = [
            row["id"]
            for row in conn.execute(
                """
                SELECT id FROM pins
                 WHERE private = 0 AND suspended = 0 AND zoom >= 4 AND zoom < 10
                 ORDER BY datetime(created_at) DESC, title COLLATE NOCASE ASC, id ASC
                 LIMIT 5
                """
            )
        ]
    assert [pin["id"] for pin in newest["pins"]] == expected_newest

    first = client.get(
        "/public/pins", params={"sort": "title", "limit": 3}
    ).json()
    second = client.get(
        "/public/pins", params={"sort": "title", "limit": 3, "offset": 3}
    ).json()
    everything = client.get(
        "/public/pins", params={"sort": "title", "limit": 1000}
    ).json()
    assert [pin["id"] for pin in first["pins"] + second["pins"]] == [
        pin["id"] for pin in everything["pins"][:6]
    ]
    assert first["offset"] == 0
    assert second["offset"] == 3

    assert client.get(
        "/public/pins", params={"sort": "nope"}
    ).status_code == 400
    assert client.get(
        "/public/pins", params={"sort": "distance"}
    ).status_code == 400


def test_public_pins_validate_geo_filters(client):
    for params in (
        {"near_lat": 53.8},
        {"near_lng": -1.5},
        {"near_lat": 53.8, "near_lng": -1.5},
        {"radius_km": 1},
        {"near_lat": 53.8, "near_lng": -1.5, "radius_km": 1, "radius_m": 1000},
    ):
        assert client.get("/public/pins", params=params).status_code == 400
    assert client.get(
        "/public/pins", params={"near_lat": 91, "near_lng": 0, "radius_km": 1}
    ).status_code == 422
    assert client.get(
        "/public/pins", params={"near_lat": 0, "near_lng": 0, "radius_km": 0}
    ).status_code == 422


def test_public_pins_search_by_named_area(client):
    italy = pin_id("Italy")
    initial = client.get(
        "/public/pins", params={"country": "Italy", "limit": 1000}
    ).json()
    assert italy in {pin["id"] for pin in initial["pins"]}

    france = client.get(
        "/public/pins", params={"country": "France", "limit": 1000}
    ).json()
    assert italy not in {pin["id"] for pin in france["pins"]}

    client.post("/auth/logout")
    email = "area-search@example.test"
    register(client, email)
    login(client, email)
    created: list[int] = []
    try:
        def make(title: str, tags: list[str]) -> int:
            pin = client.post(
                "/pins",
                json={
                    "latitude": 43,
                    "longitude": 11,
                    "zoom": 9,
                    "title": title,
                    "tags": tags,
                    "allow_near_duplicate": True,
                },
            ).json()
            created.append(pin["id"])
            return pin["id"]

        make("Area structured", ["country:italy", "area_test"])
        make("Area entity", ["italy", "area_test"])
        make("Area pair", ["country", "italy", "area_test"])
        make("Area literal", ["country=italy", "area_test"])
        make("Area state", ["country:italy", "state:tuscany", "area_test"])
        make(
            "Area both",
            ["country:italy", "state:tuscany", "county:florence", "area_test"],
        )
        make("Area ward", ["ward:centro", "area_test"])

        def ids(**params):
            query = {"tags": "area_test", "limit": 100, **params}
            response = client.get("/public/pins", params=query)
            assert response.status_code == 200, response.text
            return {pin["id"] for pin in response.json()["pins"]}

        assert len(ids(country="Italy")) == 6
        assert len(ids(state="Tuscany")) == 2
        assert len(ids(country="Italy", state="Tuscany")) == 2
        assert len(ids(county="Florence")) == 1
        assert len(ids(country="France")) == 0
        assert len(ids(ward="Centro")) == 1

        # A local pin tagged with the country is included; the entity pin is
        # matched by its own level tag and its title.
        assert len(ids(country="italy")) == 6
        assert len(ids(country="Italy", tags="area_test,-italy")) == 4

        # A value with no name, a duplicate level and too many levels are
        # refused rather than silently ignored.
        assert client.get(
            "/public/pins", params={"country": ""}
        ).status_code == 400
        assert client.get(
            "/public/pins",
            params=[("country", "Italy"), ("country", "France")],
        ).status_code == 400
        too_many = {
            "country": "Italy",
            "state": "Tuscany",
            "county": "Florence",
            "ward": "Centro",
            "city": "Florence",
            "town": "Fiesole",
        }
        assert client.get("/public/pins", params=too_many).status_code == 400
    finally:
        for pin_value in created:
            client.post(f"/pins/{pin_value}/delete")
        client.post("/auth/logout")


def test_public_pins_limit_and_total(client):
    everything = client.get("/public/pins").json()
    assert everything["total"] == len(everything["pins"])
    assert everything["offset"] == 0
    assert everything["limit"] == 1000

    limited = client.get("/public/pins", params={"limit": 3}).json()
    assert limited["total"] == everything["total"]
    assert len(limited["pins"]) == 3
    assert limited["limit"] == 3

    skipped = client.get("/public/pins", params={"limit": 3, "offset": 2}).json()
    assert [pin["id"] for pin in skipped["pins"]] == [
        pin["id"] for pin in everything["pins"][2:5]
    ]
    assert skipped["offset"] == 2


def test_public_pins_validate_the_zoom_band(client):
    for params in (
        {"min_zoom": 5, "max_zoom": 5},
        {"min_zoom": 6, "max_zoom": 4},
    ):
        assert client.get("/public/pins", params=params).status_code == 400
    assert client.get("/public/pins", params={"min_zoom": -1}).status_code == 422
    assert client.get("/public/pins", params={"min_zoom": 23}).status_code == 422
    assert client.get("/public/pins", params={"max_zoom": 24}).status_code == 422


def test_public_pin_returns_all_text(client):
    leeds = pin_id("Leeds")
    response = client.get(f"/public/pins/{leeds}")
    assert response.status_code == 200
    pin = response.json()
    assert pin["title"] == "Leeds"
    assert pin["author"] == "Tramontana"
    assert pin["zoom"] == 9
    assert "leeds" in pin["tags"]
    assert pin["created_at"] and pin["updated_at"]
    assert "https://api.example.test/media/legacy/" in pin["story"]
    assert pin["rows"]
    assert all("format" in row for row in pin["rows"])
    # The public shape is the information, not the app's rendered HTML.
    assert "story_html" not in pin


def test_public_pin_hides_private_and_suspended_pins(client):
    with db.connect() as conn:
        user_id = conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
        private_id = conn.execute(
            """
            INSERT INTO pins
                (user_id, latitude, longitude, zoom, title, story, story_format, private)
            VALUES (?, 0, 0, 4, 'A private public-API pin', 'secret', 'markdown', 1)
            """,
            (user_id,),
        ).lastrowid
        suspended_id = conn.execute(
            """
            INSERT INTO pins
                (user_id, latitude, longitude, zoom, title, story, story_format, suspended)
            VALUES (?, 0, 0, 4, 'A suspended public-API pin', 'hidden', 'markdown', 1)
            """,
            (user_id,),
        ).lastrowid
        conn.commit()
    try:
        assert client.get(f"/public/pins/{private_id}").status_code == 404
        assert client.get(f"/public/pins/{suspended_id}").status_code == 404
        listed = {
            pin["id"]
            for pin in client.get("/public/pins", params={"limit": 1000}).json()["pins"]
        }
        assert private_id not in listed
        assert suspended_id not in listed
    finally:
        with db.connect() as conn:
            conn.execute(
                "DELETE FROM pins WHERE id IN (?, ?)", (private_id, suspended_id)
            )
            conn.commit()


def test_public_api_is_readable_from_any_origin(client):
    origin = "https://third-party.example"
    response = client.get(
        "/public/pins", params={"limit": 1}, headers={"Origin": origin}
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-credentials"] == "true"

    preflight = client.options(
        "/public/pins",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    assert preflight.status_code == 204
    assert preflight.headers["access-control-allow-origin"] == origin
    assert preflight.headers["access-control-allow-credentials"] == "true"
    assert "GET" in preflight.headers["access-control-allow-methods"]

    # Without an Origin there is no credential mode to satisfy, so `*` is fine.
    plain = client.get("/public/pins", params={"limit": 1})
    assert plain.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in plain.headers

    # The public routes echo the UI's origin too, rather than the UI's
    # credentialed exact-origin header being lost.
    ui_response = client.get(
        "/public/pins", params={"limit": 1}, headers={"Origin": "http://localhost:8080"}
    )
    assert ui_response.headers["access-control-allow-origin"] == "http://localhost:8080"
    assert ui_response.headers["access-control-allow-credentials"] == "true"



def test_tags_are_counted_from_public_pins(client):
    response = client.get("/tags")
    assert response.status_code == 200
    tags = {tag["name"]: tag["count"] for tag in response.json()}
    assert tags["leeds"] == 6
    assert "apricale" not in tags


def test_tags_follow_the_viewport(client):
    client.post("/auth/logout")
    email = "tag-scope@example.test"
    register(client, email)
    login(client, email)
    near = client.post(
        "/pins",
        json={
            "latitude": 20, "longitude": 20, "zoom": 4,
            "title": "Near tag pin", "tags": ["scope_near"],
        },
    ).json()
    far = client.post(
        "/pins",
        json={
            "latitude": 50, "longitude": 50, "zoom": 4,
            "title": "Far tag pin", "tags": ["scope_far"],
        },
    ).json()

    params = {"north": 21, "south": 19, "west": 19, "east": 21, "zoom": 4, "limit": 100}
    names = {tag["name"] for tag in client.get("/tags", params=params).json()}
    assert "scope_near" in names
    assert "scope_far" not in names
    assert client.get("/tags", params={"north": 21}).status_code == 400

    global_names = {tag["name"] for tag in client.get("/tags", params={"limit": 100}).json()}
    assert {"scope_near", "scope_far"} <= global_names

    client.post(f"/pins/{near['id']}/delete")
    client.post(f"/pins/{far['id']}/delete")
    client.post("/auth/logout")


def test_private_pin_tags_are_visible_only_to_their_owner(client):
    email = "tag-private-owner@example.test"
    register(client, email)
    login(client, email)
    pin = client.post(
        "/pins",
        json={
            "latitude": 30, "longitude": 30, "zoom": 4,
            "title": "Private tag pin", "tags": ["scope_private"], "private": True,
        },
    ).json()
    params = {"north": 31, "south": 29, "west": 29, "east": 31, "zoom": 4, "limit": 100}
    names = {tag["name"] for tag in client.get("/tags", params=params).json()}
    assert "scope_private" in names

    client.post("/auth/logout")
    names = {tag["name"] for tag in client.get("/tags", params=params).json()}
    assert "scope_private" not in names

    login(client, email)
    client.post(f"/pins/{pin['id']}/delete")
    client.post("/auth/logout")


def test_legacy_photo_is_served(client):
    response = client.get("/media/legacy/2019/037/2/UK/Leeds/Leeds.jpg")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert len(response.content) > 1000


def test_cors_allows_the_configured_ui_origin(client):
    response = client.get("/health", headers={"Origin": "http://localhost:8080"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:8080"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_register_verify_login_logout(client):
    email = "alice@example.test"
    response = client.post(
        "/auth/register",
        json={
            "email": email,
            "name": "Alice",
            "username": "alice",
            "password": "correct horse battery",
        },
    )
    assert response.status_code == 200
    assert "verification" in response.json()["message"].lower()

    # Not signed in until the link is clicked.
    assert client.post("/auth/login", json={
        "email": email, "password": "correct horse battery"
    }).status_code == 403

    token = last_token("verify")
    assert client.post("/auth/verify", json={"token": token}).status_code == 200
    # Opening the link signs the browser in as well as verifying the address.
    assert client.get("/auth/me").status_code == 200
    # The token is single-use.
    assert client.post("/auth/verify", json={"token": token}).status_code == 400

    login(client, email)
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert me.json()["username"] == "alice"
    assert me.json()["email_verified"] is True

    assert client.post("/auth/logout").status_code == 200
    assert client.get("/auth/me").status_code == 401


def test_display_name_can_be_changed(client):
    client.post("/auth/logout")
    email = "change-name@example.test"
    register(client, email)
    login(client, email)
    pin = client.post(
        "/pins",
        json={
            "latitude": 9,
            "longitude": 9,
            "zoom": 4,
            "title": "A name-changing pin",
            "tags": ["test"],
        },
    ).json()

    changed = client.post("/auth/name", json={"name": "Alice Display"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["name"] == "Alice Display"
    assert client.get("/auth/me").json()["name"] == "Alice Display"
    assert client.get(f"/pins/{pin['id']}").json()["author"] == "Alice Display"

    assert client.post("/auth/name", json={"name": "   "}).status_code == 400
    assert client.post("/auth/name", json={"name": "x" * 81}).status_code == 400
    assert client.post("/auth/name", json={"name": "A <name>"}).status_code == 400
    client.post(f"/pins/{pin['id']}/delete")
    client.post("/auth/logout")


def test_username_can_be_changed(client):
    client.post("/auth/logout")
    email = "rename-me@example.test"
    register(client, email)
    login(client, email)

    changed = client.post("/auth/username", json={"username": "Renamed_Me"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["username"] == "renamed_me"
    assert client.get("/auth/me").json()["username"] == "renamed_me"

    register(client, "name-holder@example.test", username="name_holder")
    login(client, email)
    assert client.post("/auth/username", json={"username": "name_holder"}).status_code == 409
    assert client.post("/auth/username", json={"username": "ab"}).status_code == 400
    client.post("/auth/logout")


def test_password_can_be_changed(client):
    client.post("/auth/logout")
    email = "change-password@example.test"
    register(client, email)
    login(client, email)

    wrong = client.post(
        "/auth/password",
        json={"current_password": "not the password", "new_password": "new password 123"},
    )
    assert wrong.status_code == 403
    short = client.post(
        "/auth/password",
        json={"current_password": "correct horse battery", "new_password": "short"},
    )
    assert short.status_code == 400
    changed = client.post(
        "/auth/password",
        json={
            "current_password": "correct horse battery",
            "new_password": "new password 123",
        },
    )
    assert changed.status_code == 200, changed.text

    client.post("/auth/logout")
    assert client.post(
        "/auth/login", json={"email": email, "password": "correct horse battery"}
    ).status_code == 401
    login(client, email, "new password 123")
    assert client.get("/auth/me").json()["email"] == email
    client.post("/auth/logout")


def test_email_change_is_confirmed_by_email(client):
    client.post("/auth/logout")
    old_email = "old-address@example.test"
    new_email = "new-address@example.test"
    register(client, old_email)
    login(client, old_email)

    wrong = client.post(
        "/auth/email",
        json={"email": new_email, "password": "not the password"},
    )
    assert wrong.status_code == 403
    request = client.post(
        "/auth/email",
        json={"email": new_email, "password": "correct horse battery"},
    )
    assert request.status_code == 200, request.text
    block = (TMP / "mail.log").read_text(encoding="utf-8").rsplit("=== ", 1)[-1]
    assert f"To: {new_email}" in block
    token = last_email_token()

    # The old address still works until the new one is confirmed.
    assert client.get("/auth/me").json()["email"] == old_email
    client.post("/auth/logout")
    login(client, old_email)
    client.post("/auth/logout")

    confirmed = client.post("/auth/email/confirm", json={"token": token})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["email"] == new_email
    assert client.post("/auth/email/confirm", json={"token": token}).status_code == 400

    login(client, new_email)
    assert client.get("/auth/me").json()["email"] == new_email
    client.post("/auth/logout")
    log = (TMP / "mail.log").read_text(encoding="utf-8")
    assert "Your Here On The Map email was changed" in log


def test_email_change_rejects_a_taken_address(client):
    client.post("/auth/logout")
    register(client, "address-owner@example.test")
    client.post("/auth/logout")
    register(client, "address-other@example.test")
    login(client, "address-owner@example.test")

    taken = client.post(
        "/auth/email",
        json={"email": "address-other@example.test", "password": "correct horse battery"},
    )
    assert taken.status_code == 409
    same = client.post(
        "/auth/email",
        json={"email": "address-owner@example.test", "password": "correct horse battery"},
    )
    assert same.status_code == 400
    client.post("/auth/logout")


def test_usernames_are_unique_and_case_insensitive(client):
    client.post("/auth/logout")
    first = client.post(
        "/auth/register",
        json={
            "email": "unique-one@example.test",
            "name": "Unique One",
            "username": "Unique_One",
            "password": "correct horse battery",
        },
    )
    assert first.status_code == 200, first.text
    token = last_token("verify")

    duplicate = client.post(
        "/auth/register",
        json={
            "email": "unique-two@example.test",
            "name": "Unique Two",
            "username": "unique_one",
            "password": "correct horse battery",
        },
    )
    assert duplicate.status_code == 409

    invalid = client.post(
        "/auth/register",
        json={
            "email": "unique-three@example.test",
            "name": "Unique Three",
            "username": "ab",
            "password": "correct horse battery",
        },
    )
    assert invalid.status_code == 400

    assert client.post("/auth/verify", json={"token": token}).status_code == 200
    assert client.get("/auth/me").json()["username"] == "unique_one"
    client.post("/auth/logout")


def test_seeded_users_have_unique_usernames(client):
    with db.connect() as conn:
        usernames = [
            row["username"] for row in conn.execute("SELECT username FROM users")
        ]
    assert usernames and all(usernames)
    assert len({name.lower() for name in usernames}) == len(usernames)


def test_verification_keeps_an_existing_session(client):
    register(client, "first-verify@example.test")
    assert client.get("/auth/me").json()["email"] == "first-verify@example.test"

    response = client.post("/auth/register", json={
        "email": "second-verify@example.test",
        "name": "Second Person",
        "username": "secondverify",
        "password": "correct horse battery",
    })
    assert response.status_code == 200
    token = last_token("verify")
    assert client.post("/auth/verify", json={"token": token}).status_code == 200

    # The link verified the new address but did not sign the browser out of
    # the account it was already using.
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "first-verify@example.test"


def test_password_reset(client):
    email = "bob@example.test"
    register(client, email, "old password 123")

    assert client.post("/auth/forgot", json={"email": email}).status_code == 200
    token = last_token("reset")
    response = client.post(
        "/auth/reset", json={"token": token, "password": "new password 456"}
    )
    assert response.status_code == 200
    assert client.post(
        "/auth/login", json={"email": email, "password": "old password 123"}
    ).status_code == 401
    login(client, email, "new password 456")


def test_owner_can_create_update_and_delete_a_pin(client):
    email = "carol@example.test"
    register(client, email)
    login(client, email)

    created = client.post(
        "/pins",
        json={
            "latitude": 51.5,
            "longitude": -0.12,
            "zoom": 15,
            "title": "A test pin",
            "story": "A **markdown** story.",
            "tags": ["Test", "London"],
        },
    )
    assert created.status_code == 201, created.text
    pin = created.json()
    assert pin["mine"] is True
    assert pin["tags"] == ["london", "test"]

    updated = client.post(
        f"/pins/{pin['id']}/update",
        json={"title": "An edited test pin", "private": True},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "An edited test pin"
    assert updated.json()["private"] is True

    # It is private now, so an anonymous reader cannot fetch it.
    client.post("/auth/logout")
    assert client.get(f"/pins/{pin['id']}").status_code == 404

    # The owner can still delete it.
    login(client, email)
    deleted = client.post(f"/pins/{pin['id']}/delete")
    assert deleted.status_code == 200
    assert client.get(f"/pins/{pin['id']}").status_code == 404


def test_another_user_cannot_delete_your_pin(client):
    owner = "dave@example.test"
    register(client, owner)
    login(client, owner)
    pin = client.post(
        "/pins",
        json={"latitude": 1, "longitude": 1, "zoom": 4, "title": "Dave's pin", "tags": ["test"]},
    ).json()
    client.post("/auth/logout")

    register(client, "erin@example.test")
    login(client, "erin@example.test")
    assert client.post(f"/pins/{pin['id']}/delete").status_code == 403


def test_admin_author_is_not_named(client):
    email = "admin-pins@example.test"
    register(client, email)
    login(client, email)
    pin = client.post(
        "/pins",
        json={"latitude": 3, "longitude": 3, "zoom": 4, "title": "A staff pin", "tags": ["test"]},
    ).json()
    assert pin["author"] == "Test Person"

    with db.connect() as conn:
        conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (email,))
        conn.commit()

    assert client.get(f"/pins/{pin['id']}").json()["author"] == ""
    listing = client.get(
        "/pins",
        params={"north": 10, "south": 0, "west": 0, "east": 10, "zoom": 4, "limit": 100},
    )
    assert listing.status_code == 200
    found = [item for item in listing.json()["pins"] if item["id"] == pin["id"]]
    assert found and found[0]["author"] == ""


def test_legacy_author_can_claim_their_pins(client):
    email = "graham@eclecity.net"
    register(client, email, "a long enough password")
    login(client, email, "a long enough password")

    # The 2019 pins are already owned by the legacy row with this address.
    response = client.get(
        "/pins",
        params={"north": 60, "south": 35, "west": -10, "east": 20, "zoom": 4, "limit": 100},
    )
    assert response.status_code == 200
    assert any(pin["mine"] for pin in response.json()["pins"])


def test_markdown_story_is_sanitised(client):
    email = "frank@example.test"
    register(client, email)
    login(client, email)
    pin = client.post(
        "/pins",
        json={
            "latitude": 2,
            "longitude": 2,
            "zoom": 4,
            "title": "Sanitise me",
            "story": '<img src=x onerror="alert(1)"> **safe**',
            "tags": ["test"],
        },
    ).json()
    html = pin["story_html"]
    assert "onerror" not in html
    assert "<strong>safe</strong>" in html
    client.post(f"/pins/{pin['id']}/delete")


def test_old_empty_pins_are_purged_on_retrieval(client):
    from app import pins

    with db.connect() as conn:
        user_id = conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
        old = conn.execute(
            """
            INSERT INTO pins
                (user_id, latitude, longitude, zoom, title, story, story_format,
                 private, created_at, updated_at)
            VALUES (?, 3, 3, 4, 'Old empty pin', '', 'markdown', 0,
                    datetime('now', '-31 days'), datetime('now', '-31 days'))
            """,
            (user_id,),
        ).lastrowid
        recent = conn.execute(
            """
            INSERT INTO pins
                (user_id, latitude, longitude, zoom, title, story, story_format,
                 private, created_at, updated_at)
            VALUES (?, 3, 3, 4, 'Recent empty pin', '', 'markdown', 0,
                    datetime('now'), datetime('now'))
            """,
            (user_id,),
        ).lastrowid

    previous = pins.settings.empty_pin_days
    object.__setattr__(pins.settings, "empty_pin_days", 30)
    try:
        # Retrieval runs the sweep; the old pin is gone, the recent one stays.
        assert client.get(f"/pins/{old}").status_code == 404
        assert client.get(f"/pins/{recent}").status_code == 200
    finally:
        object.__setattr__(pins.settings, "empty_pin_days", previous)
        with db.connect() as conn:
            conn.execute("DELETE FROM pins WHERE id = ?", (recent,))




def test_legacy_story_becomes_markdown_rows(client):
    pin = client.get(f"/pins/{pin_id('Leeds')}").json()
    assert len(pin["rows"]) >= 2
    assert pin["story"].startswith("![")
    assert "<p" not in pin["story"]
    assert pin["rows"][0]["format"] == "image"
    assert pin["rows"][0]["layout"] == "full"
    assert all(
        (row["format"] == "text" and row["markdown"])
        or (row["format"] == "image" and row["src"])
        for row in pin["rows"]
    )
    assert "<p>" in pin["story_html"]


def test_new_story_is_stored_as_a_json_envelope(client):
    email = "story-sections@example.test"
    register(client, email)
    login(client, email)
    pin = client.post(
        "/pins",
        json={
            "latitude": 4, "longitude": 4, "zoom": 4,
            "title": "A sectioned pin",
            "story": "First paragraph.\n\nSecond paragraph.",
            "tags": ["test"],
        },
    ).json()
    assert len(pin["rows"]) == 2
    assert all(row["format"] == "text" for row in pin["rows"])
    assert pin["rows"][0]["markdown"] == "First paragraph."
    assert pin["rows"][1]["markdown"] == "Second paragraph."

    with db.connect() as conn:
        stored = conn.execute(
            "SELECT story, story_format FROM pins WHERE id = ?", (pin["id"],)
        ).fetchone()
    assert stored["story_format"] == "markdown"
    envelope = json.loads(stored["story"])
    assert envelope["version"] == 3
    assert envelope["rows"][0]["markdown"] == pin["rows"][0]["markdown"]

    empty = client.post(
        "/pins",
        json={
            "latitude": 4, "longitude": 4, "zoom": 4,
            "title": "An empty pin", "tags": ["test"],
            "allow_near_duplicate": True,
        },
    ).json()
    with db.connect() as conn:
        blank = conn.execute(
            "SELECT story FROM pins WHERE id = ?", (empty["id"],)
        ).fetchone()
    # Blank stays blank so the lazy sweep still recognises it.
    assert blank["story"] == ""


def test_flat_html_rows_are_converted_on_migration(client):
    with db.connect() as conn:
        owner = conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
        cursor = conn.execute(
            "INSERT INTO pins (user_id, latitude, longitude, zoom, title, story, story_format)"
            " VALUES (?, 5, 5, 4, 'A flat row', ?, 'html')",
            (owner, "<p>Hello</p><p><img src=\"/media/x.jpg\" /></p>"),
        )
        conn.commit()
        db._migrate(conn)
        row = conn.execute(
            "SELECT story, story_format FROM pins WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        conn.execute("DELETE FROM pins WHERE id = ?", (cursor.lastrowid,))
        conn.commit()

    assert row["story_format"] == "markdown"
    rows = json.loads(row["story"])["rows"]
    assert rows[0]["markdown"] == "Hello"
    assert rows[1]["format"] == "image"
    assert rows[1]["src"] == "/media/x.jpg"


def test_pins_ignore_lower_zoom_levels(client):
    response = client.get(
        "/pins",
        params={"north": 90, "south": -90, "west": -180, "east": 180, "zoom": 10, "limit": 100},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["pins"]
    assert all(pin["zoom"] >= 10 for pin in body["pins"])


def test_pins_fill_current_then_higher_levels(client):
    response = client.get(
        "/pins",
        params={"north": 90, "south": -90, "west": -180, "east": 180, "zoom": 6, "limit": 100},
    )
    body = response.json()
    levels = [pin["zoom"] for pin in body["pins"]]
    assert levels == sorted(levels)
    assert all(level >= 6 for level in levels)
    assert body["has_more"] is False


def test_pin_seed_is_stable(client):
    params = {
        "north": 90, "south": -90, "west": -180, "east": 180,
        "zoom": 4, "limit": 5, "seed": "alpha",
    }
    first = client.get("/pins", params=params).json()
    second = client.get("/pins", params=params).json()
    assert first["seed"] == "alpha"
    assert [pin["id"] for pin in first["pins"]] == [pin["id"] for pin in second["pins"]]
    assert len(first["pins"]) == 5
    assert first["has_more"] is True

def test_traffic_is_counted(client):
    client.get("/health")
    with db.connect() as conn:
        row = conn.execute(
            "SELECT count FROM traffic WHERE day = ? AND route = '/health'",
            (usage.today(),),
        ).fetchone()
    assert row is not None and row["count"] >= 1


def test_admin_usage_and_translation_alerts(client):
    client.post("/auth/logout")
    assert client.get("/admin/usage").status_code == 401

    email = "usage-admin@example.test"
    register(client, email)
    login(client, email)
    assert client.get("/admin/usage").status_code == 403

    with db.connect() as conn:
        conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (email,))
        conn.commit()

    body = client.get("/admin/usage").json()
    assert "today" in body and "translation" in body

    budget = usage.settings.translate_free_chars
    usage.record_translation(int(budget * 0.81))
    with db.connect() as conn:
        keys = {row["key"] for row in conn.execute("SELECT key FROM alerts")}
    assert any(key.endswith(":50") for key in keys)
    assert any(key.endswith(":80") for key in keys)
    assert not any(key.endswith(":100") for key in keys)

    # A second crossing does not send the same threshold again.
    count = len(keys)
    usage.record_translation(1)
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM alerts").fetchone()[0] == count

    # 100% is announced once.
    usage.record_translation(int(budget * 0.2))
    with db.connect() as conn:
        keys = {row["key"] for row in conn.execute("SELECT key FROM alerts")}
    assert any(key.endswith(":100") for key in keys)

def test_pin_records_its_language(client):
    email = "lang-pin@example.test"
    register(client, email)
    login(client, email)
    pin = client.post(
        "/pins",
        json={
            "lang": "fr", "latitude": 6, "longitude": 6, "zoom": 4,
            "title": "Une épingle", "tags": ["test"],
        },
    ).json()
    assert pin["lang"] == "fr"
    assert client.get(f"/pins/{pin['id']}").json()["lang"] == "fr"

    default = client.post(
        "/pins",
        json={
            "latitude": 6, "longitude": 6, "zoom": 4,
            "title": "A default pin", "tags": ["test"],
            "allow_near_duplicate": True,
        },
    ).json()
    assert default["lang"] == "en"


def test_pin_zoom_is_limited_to_19(client):
    email = "zoom-limit@example.test"
    register(client, email)
    login(client, email)
    base = {
        "latitude": 6.4, "longitude": 6.4, "title": "Zoom limit",
        "tags": ["test"],
    }
    too_deep = client.post("/pins", json={**base, "zoom": 20})
    assert too_deep.status_code == 400
    created = client.post("/pins", json={**base, "zoom": 19})
    assert created.status_code == 201, created.text
    assert created.json()["zoom"] == 19
    assert client.get(
        "/pins", params={"north": 7, "south": 6, "west": 6, "east": 7, "zoom": 20}
    ).status_code == 422
    client.post(f"/pins/{created.json()['id']}/delete")


def test_pin_records_its_source(client):
    email = "source-pin@example.test"
    register(client, email)
    login(client, email)
    pin = client.post(
        "/pins",
        json={
            "latitude": 6.2, "longitude": 6.2, "zoom": 4,
            "title": "A sourced pin", "tags": ["test"],
            "source": "  Wikipedia  ",
            "sources": [
                {"name": "Wikipedia (CC BY-SA 4.0)",
                 "url": "https://en.wikipedia.org/wiki/France"}
            ],
        },
    ).json()
    assert pin["source"] == "Wikipedia"
    assert pin["sources"] == [
        {"name": "Wikipedia (CC BY-SA 4.0)",
         "url": "https://en.wikipedia.org/wiki/France"}
    ]
    assert client.get(f"/pins/{pin['id']}").json()["sources"] == pin["sources"]

    public = client.get(f"/public/pins/{pin['id']}")
    assert public.status_code == 200
    assert public.json()["source"] == "Wikipedia"
    assert public.json()["sources"] == pin["sources"]

    changed = client.post(
        f"/pins/{pin['id']}/update",
        json={
            "source": "OpenStreetMap and Wikipedia",
            "sources": (
                "https://www.openstreetmap.org/copyright, "
                "https://en.wikipedia.org/wiki/France"
            ),
        },
    )
    assert changed.status_code == 200
    assert changed.json()["source"] == "OpenStreetMap and Wikipedia"
    assert [item["name"] for item in changed.json()["sources"]] == [
        "www.openstreetmap.org", "Wikipedia"
    ]

    unchanged = client.post(f"/pins/{pin['id']}/update", json={"title": "Renamed"})
    assert unchanged.json()["source"] == "OpenStreetMap and Wikipedia"
    assert len(unchanged.json()["sources"]) == 2

    cleared = client.post(
        f"/pins/{pin['id']}/update", json={"source": "", "sources": []}
    )
    assert cleared.json()["source"] == ""
    assert cleared.json()["sources"] == []
    client.post(f"/pins/{pin['id']}/delete")


def test_pin_source_is_limited(client):
    email = "source-limit@example.test"
    register(client, email)
    login(client, email)
    base = {"latitude": 6.3, "longitude": 6.3, "zoom": 4, "title": "Source limit", "tags": ["test"]}
    too_long = client.post("/pins", json={**base, "source": "x" * 501})
    assert too_long.status_code == 422
    too_many = client.post(
        "/pins",
        json={**base, "sources": [f"https://example.test/{n}" for n in range(9)]},
    )
    assert too_many.status_code == 422
    bad_url = client.post(
        "/pins",
        json={**base, "sources": [{"name": "Bad", "url": "javascript:alert(1)"}]},
    )
    assert bad_url.status_code == 422
    created = client.post("/pins", json={**base, "source": "   "})
    assert created.status_code == 201
    assert created.json()["source"] == ""
    assert created.json()["sources"] == []
    client.post(f"/pins/{created.json()['id']}/delete")


def test_country_source_upgrade_uses_exact_titles_and_drops_old_rows(client):
    with db.connect() as conn:
        user_id = conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
        # An ordinary pin whose title normalises to the country name must not
        # be treated as the country pin: the archive has one, and an earlier
        # test may already have purged it as empty.
        legacy = conn.execute(
            """
            INSERT INTO pins
                (user_id, latitude, longitude, zoom, title, source, story,
                 story_format, private, legacy_id)
            VALUES (?, 46, 2, 4, 'France', '', 'A story about France',
                    'markdown', 0, 9000001)
            """,
            (user_id,),
        ).lastrowid
        cursor = conn.execute(
            """
            INSERT INTO pins
                (user_id, latitude, longitude, zoom, title, source, story,
                 story_format, private)
            VALUES (?, 46, 2, 5, 'France 🇫🇷', '',
                    '{"version":3,"rows":[{"format":"text","markdown":"**Land area:** 1 km²"},{"format":"text","markdown":"[Wikipedia](https://en.wikipedia.org/wiki/France)"},{"format":"text","markdown":"**Sources:** old attribution"}]}',
                    'markdown', 0)
            """,
            (user_id,),
        )
        country_id = cursor.lastrowid
        conn.execute("DELETE FROM meta WHERE key = 'country_sources_v3'")
        conn.commit()

        db._upgrade_country_sources(conn)
        country = conn.execute(
            "SELECT source, sources, story FROM pins WHERE id = ?", (country_id,)
        ).fetchone()
        assert country["source"].startswith("mledoze/countries (ODbL)")
        assert "Wikipedia (CC BY-SA 4.0): https://en.wikipedia.org/wiki/France" in country["source"]
        sources = json.loads(country["sources"])
        assert len(sources) == 4
        assert sources[-1] == {
            "name": "Wikipedia (CC BY-SA 4.0)",
            "url": "https://en.wikipedia.org/wiki/France",
        }
        assert "**Land area:** 1 km²" in country["story"]
        assert "**Sources:**" not in country["story"]
        assert "[Wikipedia]" not in country["story"]

        untouched = conn.execute(
            "SELECT story, source FROM pins WHERE id = ?", (legacy,)
        ).fetchone()
        assert untouched["story"] == "A story about France"
        assert untouched["source"] == ""

        conn.execute("DELETE FROM pins WHERE id IN (?, ?)", (country_id, legacy))
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value)"
            " VALUES ('country_sources_v3', datetime('now'))"
        )
        conn.commit()

def test_user_language_is_recorded_and_changeable(client):
    client.post("/auth/logout")
    email = "lang-user@example.test"
    response = client.post("/auth/register", json={
        "email": email,
        "name": "Lang User",
        "username": "languser",
        "password": "correct horse battery",
        "lang": "fr",
    })
    assert response.status_code == 200
    token = last_token("verify")
    assert client.post("/auth/verify", json={"token": token}).status_code == 200
    assert client.get("/auth/me").json()["lang"] == "fr"

    changed = client.post("/auth/lang", json={"lang": "de"})
    assert changed.status_code == 200
    assert changed.json()["lang"] == "de"
    assert client.get("/auth/me").json()["lang"] == "de"

    # A registration without a language gets the default.
    client.post("/auth/logout")
    response = client.post("/auth/register", json={
        "email": "lang-default@example.test",
        "name": "Default User",
        "username": "langdefault",
        "password": "correct horse battery",
    })
    assert response.status_code == 200
    with db.connect() as conn:
        row = conn.execute(
            "SELECT lang FROM users WHERE email = ?", ("lang-default@example.test",)
        ).fetchone()
    assert row["lang"] == "en"

    # Only a signed-in user can change it.
    client.post("/auth/logout")
    assert client.post("/auth/lang", json={"lang": "it"}).status_code == 401

def test_pins_need_one_to_five_tags(client):
    email = "tag-limits@example.test"
    register(client, email)
    login(client, email)
    base = {"latitude": 7, "longitude": 7, "zoom": 4, "title": "Tag limits"}
    assert client.post("/pins", json=base).status_code == 400
    assert client.post("/pins", json={**base, "tags": []}).status_code == 400
    assert client.post("/pins", json={**base, "tags": ["a", "b", "c", "d", "e", "f"]}).status_code == 400

    created = client.post("/pins", json={**base, "tags": ["a", "b", "c", "d", "e"]})
    assert created.status_code == 201
    assert created.json()["tags"] == ["a", "b", "c", "d", "e"]
    assert client.post(
        f"/pins/{created.json()['id']}/update", json={"tags": []}
    ).status_code == 400


def test_tag_filter_matches_any(client):
    email = "tag-filter@example.test"
    register(client, email)
    login(client, email)
    first = client.post("/pins", json={
        "latitude": 8, "longitude": 8, "zoom": 4,
        "title": "Alpha pin", "tags": ["filter-alpha"],
    }).json()
    second = client.post("/pins", json={
        "latitude": 8, "longitude": 8, "zoom": 4,
        "title": "Beta pin", "tags": ["filter-beta"],
        "allow_near_duplicate": True,
    }).json()

    params = {"north": 9, "south": 7, "west": 7, "east": 9, "zoom": 4, "limit": 100}
    alpha = client.get("/pins", params={**params, "tags": "filter-alpha"}).json()["pins"]
    assert {pin["id"] for pin in alpha} == {first["id"]}
    both = client.get("/pins", params={**params, "tags": "filter-alpha,filter-beta"}).json()["pins"]
    assert {pin["id"] for pin in both} == {first["id"], second["id"]}


def test_tag_backfill_gives_country_and_story(client):
    with db.connect() as conn:
        owner = conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
        country = conn.execute(
            "INSERT INTO pins (user_id, latitude, longitude, zoom, title, story)"
            " VALUES (?, 9, 9, 4, 'France 🇫🇷', 'A country')",
            (owner,),
        ).lastrowid
        other = conn.execute(
            "INSERT INTO pins (user_id, latitude, longitude, zoom, title, story)"
            " VALUES (?, 9, 9, 4, 'Something else', 'A story')",
            (owner,),
        ).lastrowid
        conn.commit()
        db._tag_pins(conn)
        def tags(pin_id):
            return {row["name"] for row in conn.execute(
                "SELECT t.name FROM tags t JOIN pin_tags pt ON pt.tag_id = t.id"
                " WHERE pt.pin_id = ?", (pin_id,)
            )}
        # 'France 🇫🇷' is a title from the country seed: the canonical tag.
        assert tags(country) == {"country"}
        assert tags(other) == {"story"}
        conn.execute("DELETE FROM pins WHERE id IN (?, ?)", (country, other))
        conn.commit()



def test_editor_rows_round_trip_with_images_and_headings(client):
    email = "rows@example.test"
    register(client, email)
    login(client, email)
    rows = [
        {"format": "heading1", "text": "A top heading"},
        {"format": "text", "markdown": "A paragraph with a [link](https://example.com)."},
        {
            "format": "image",
            "layout": "left",
            "src": "/media/legacy/2019/037/2/UK/Leeds/Leeds.jpg",
            "alt": "Leeds",
            "width": 33,
            "markdown": "Text **beside** the picture.",
        },
        {
            "format": "image",
            "layout": "right",
            "src": "/media/legacy/2019/037/2/UK/Leeds/Leeds.jpg",
            "alt": "Leeds again",
            "width": 40,
            "markdown": "Text on the other side.",
        },
        {
            "format": "image",
            "layout": "center",
            "src": "/media/legacy/2019/037/2/UK/Leeds/Leeds.jpg",
            "alt": "Centred",
            "width": 50,
        },
        {"format": "heading3", "text": "A small heading"},
    ]
    response = client.post(
        "/pins",
        json={
            "latitude": 1, "longitude": 1, "zoom": 4,
            "title": "Styled rows", "rows": rows, "tags": ["test"],
        },
    )
    assert response.status_code == 201, response.text
    pin = response.json()
    assert [row["format"] for row in pin["rows"]] == [
        "heading1", "text", "image", "image", "image", "heading3"
    ]
    # Optional fields are empty strings, not null, so the editor has nothing
    # to turn into "null" or "undefined".
    assert pin["rows"][0]["markdown"] == ""
    assert pin["rows"][1]["src"] == ""
    assert pin["rows"][2]["text"] == ""
    assert pin["rows"][2]["markdown"] == "Text **beside** the picture."
    html = pin["story_html"]
    assert "<h1>A top heading</h1>" in html
    assert "<h3>A small heading</h3>" in html
    assert 'class="story-image-row story-image-left"' in html
    assert 'class="story-image-row story-image-right"' in html
    assert "story-image-center" in html
    assert "--story-image-size:33%" in html
    assert "story-image-text" in html
    assert "https://api.example.test/media/legacy/" in html

    # The same rows can be saved back through the update route.
    response = client.post(
        f"/pins/{pin['id']}/update",
        json={"rows": rows[:2], "title": "Styled rows", "tags": ["test"]},
    )
    assert response.status_code == 200, response.text
    assert [row["format"] for row in response.json()["rows"]] == ["heading1", "text"]


def test_links_to_other_pins_are_rendered_for_the_page(client):
    email = "pinlinks@example.test"
    register(client, email)
    login(client, email)
    response = client.post(
        "/pins",
        json={
            "latitude": 2, "longitude": 2, "zoom": 4,
            "title": "A link pin",
            "rows": [
                {"format": "text", "markdown": "See [Leeds](pin:42) and [the web](https://example.com)."}
            ],
            "tags": ["test"],
        },
    )
    assert response.status_code == 201, response.text
    html = response.json()["story_html"]
    assert 'href="?pin=42"' in html
    assert 'data-pin="42"' in html
    assert 'href="https://example.com"' in html


def test_an_image_needs_a_valid_source(client):
    email = "badimage@example.test"
    register(client, email)
    login(client, email)
    response = client.post(
        "/pins",
        json={
            "latitude": 3, "longitude": 3, "zoom": 4,
            "title": "A bad image",
            "rows": [{"format": "image", "layout": "full", "src": "javascript:alert(1)"}],
            "tags": ["test"],
        },
    )
    assert response.status_code == 400


def test_media_upload_requires_sign_in_and_keeps_the_bytes(client, tmp_path):
    client.cookies.clear()
    response = client.post(
        "/media",
        files={"file": ("one.png", PNG_1PX, "image/png")},
    )
    assert response.status_code == 401

    email = "uploader@example.test"
    register(client, email)
    login(client, email)
    original = settings.media_dir
    object.__setattr__(settings, "media_dir", tmp_path / "media")
    try:
        response = client.post(
            "/media",
            files={"file": ("one.png", PNG_1PX, "image/png")},
            data={"width": "1", "height": "1"},
            headers={"Origin": "http://localhost:8080"},
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["url"].startswith("https://api.example.test/media/uploads/")
        relative = body["url"].split("/media/", 1)[1]
        stored = Path(settings.media_dir) / relative
        assert stored.read_bytes() == PNG_1PX

        usage = client.get("/auth/usage")
        assert usage.status_code == 200, usage.text
        usage_body = usage.json()
        assert usage_body["bytes"] >= len(PNG_1PX)
        assert usage_body["photos"] >= 1
        assert usage_body["limit_bytes"] == settings.free_image_bytes
        assert usage_body["photo_limit"] == settings.upload_photo_limit

        original_limit = settings.free_image_bytes
        object.__setattr__(settings, "free_image_bytes", 10)
        try:
            full = client.post(
                "/media",
                files={"file": ("two.png", PNG_1PX, "image/png")},
                headers={"Origin": "http://localhost:8080"},
            )
            assert full.status_code == 413
        finally:
            object.__setattr__(settings, "free_image_bytes", original_limit)

        rejected = client.post(
            "/media",
            files={"file": ("notes.txt", b"not a picture", "text/plain")},
            headers={"Origin": "http://localhost:8080"},
        )
        assert rejected.status_code == 400
    finally:
        object.__setattr__(settings, "media_dir", original)


def test_uploads_are_map_page_only(client, tmp_path):
    client.cookies.clear()
    email = "site-only-uploader@example.test"
    register(client, email)
    login(client, email)
    original = settings.media_dir
    object.__setattr__(settings, "media_dir", tmp_path / "media-site-only")
    try:
        missing = client.post(
            "/media",
            files={"file": ("one.png", PNG_1PX, "image/png")},
        )
        assert missing.status_code == 403
        assert "map page" in missing.json()["detail"]

        elsewhere = client.post(
            "/media",
            files={"file": ("one.png", PNG_1PX, "image/png")},
            headers={"Origin": "https://elsewhere.example"},
        )
        assert elsewhere.status_code == 403

        allowed = client.post(
            "/media",
            files={"file": ("one.png", PNG_1PX, "image/png")},
            headers={"Origin": "http://localhost:8080"},
        )
        assert allowed.status_code == 201, allowed.text

        # Uploading is not part of the public API, so it is not in the schema.
        assert "/media" not in client.get("/openapi.json").json()["paths"]
    finally:
        object.__setattr__(settings, "media_dir", original)


def test_photo_count_is_capped(client, tmp_path):
    client.cookies.clear()
    email = "photo-cap@example.test"
    register(client, email)
    login(client, email)
    original_dir = settings.media_dir
    original_cap = settings.upload_photo_limit
    object.__setattr__(settings, "media_dir", tmp_path / "media-cap")
    object.__setattr__(settings, "upload_photo_limit", 2)
    try:
        headers = {"Origin": "http://localhost:8080"}
        for name in ("one.png", "two.png"):
            response = client.post(
                "/media",
                files={"file": (name, PNG_1PX, "image/png")},
                headers=headers,
            )
            assert response.status_code == 201, response.text

        blocked = client.post(
            "/media",
            files={"file": ("three.png", PNG_1PX, "image/png")},
            headers=headers,
        )
        assert blocked.status_code == 413
        assert "at most 2 uploaded photographs" in blocked.json()["detail"]

        usage = client.get("/auth/usage").json()
        assert usage["photos"] == 2
        assert usage["photo_limit"] == 2
    finally:
        object.__setattr__(settings, "media_dir", original_dir)
        object.__setattr__(settings, "upload_photo_limit", original_cap)


def test_version_two_rows_become_the_editor_styles(client):
    with db.connect() as conn:
        owner = conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
        stored = json.dumps({
            "version": 2,
            "rows": [
                {"format": "heading", "text": "An old heading"},
                {"format": "text", "markdown": "One paragraph.\n\nTwo paragraphs."},
                {"format": "fact", "label": "Population", "value": "68,000"},
                {"format": "link", "text": "Wikipedia", "url": "https://example.com"},
            ],
        })
        cursor = conn.execute(
            "INSERT INTO pins (user_id, latitude, longitude, zoom, title, story, story_format)"
            " VALUES (?, 6, 6, 4, 'An old envelope', ?, 'markdown')",
            (owner, stored),
        )
        conn.commit()
        db._migrate(conn)
        row = conn.execute(
            "SELECT story FROM pins WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        conn.execute("DELETE FROM pins WHERE id = ?", (cursor.lastrowid,))
        conn.commit()

    rows = json.loads(row["story"])["rows"]
    assert rows[0] == {"format": "heading2", "text": "An old heading"}
    assert [r.get("markdown") for r in rows[1:3]] == ["One paragraph.", "Two paragraphs."]
    assert rows[3]["markdown"] == "**Population:** 68,000"
    assert rows[4]["markdown"] == "[Wikipedia](https://example.com)"


def test_contact_message_is_emailed_and_stored(client):
    admin_email = "contact-admin@example.test"
    register(client, admin_email)
    with db.connect() as conn:
        # Other tests leave admins behind; this test needs the contact admin to
        # be the first/admin recipient.
        conn.execute("UPDATE users SET is_admin = 0")
        conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (admin_email,))
        conn.commit()

    sender_email = "contact-sender@example.test"
    register(client, sender_email)
    login(client, sender_email)
    with db.connect() as conn:
        sender = conn.execute(
            "SELECT id, name FROM users WHERE email = ?", (sender_email,)
        ).fetchone()

    response = client.post("/messages", json={"message": "Hello from the contact form"})
    assert response.status_code == 200, response.text

    log = (TMP / "mail.log").read_text(encoding="utf-8")
    assert "To: admin@example.test" in log
    assert "Hello from the contact form" in log
    assert f"Sender: {sender['name']} <{sender_email}> (user #{sender['id']})" in log

    with db.connect() as conn:
        row = conn.execute(
            """
            SELECT to_user_id, to_email, emailed, sender_id, sender_name,
                   sender_email
              FROM messages ORDER BY id DESC LIMIT 1
            """
        ).fetchone()
        admin_id = conn.execute(
            "SELECT id FROM users WHERE email = ?", (admin_email,)
        ).fetchone()["id"]
    assert row["to_user_id"] == admin_id
    assert row["to_email"] == "admin@example.test"
    assert bool(row["emailed"]) is True
    assert row["sender_id"] == sender["id"]
    assert row["sender_name"] == sender["name"]
    assert row["sender_email"] == sender_email

    client.post("/auth/logout")
    login(client, admin_email)
    inbox = client.get("/messages")
    assert inbox.status_code == 200, inbox.text
    payload = inbox.json()
    assert payload["unread"] == 1
    thread = payload["threads"][0]
    assert thread["other_name"] == sender["name"]
    assert "Hello from the contact form" in thread["messages"][0]["body_html"]
    reply = client.post(
        f"/messages/threads/{thread['thread_id']}/reply",
        json={"message": "The admin answer"},
    )
    assert reply.status_code == 200, reply.text
    client.post("/auth/logout")

    login(client, sender_email)
    sender_inbox = client.get("/messages").json()
    assert sender_inbox["unread"] == 1
    assert "The admin answer" in sender_inbox["threads"][0]["messages"][-1][
        "body_html"
    ]


def test_pin_message_reaches_the_owner_in_the_app(client):
    client.post("/auth/logout")
    owner_email = "message-owner@example.test"
    sender_email = "message-sender@example.test"

    register(client, owner_email)
    login(client, owner_email)
    pin = client.post(
        "/pins",
        json={
            "latitude": 7,
            "longitude": 7,
            "zoom": 4,
            "title": "A pin to ask about",
            "tags": ["test"],
        },
    ).json()
    with db.connect() as conn:
        owner_id = conn.execute(
            "SELECT id FROM users WHERE email = ?", (owner_email,)
        ).fetchone()["id"]
    client.post("/auth/logout")

    register(client, sender_email)
    login(client, sender_email)
    renamed = client.post("/auth/name", json={"name": "Sender Name"})
    assert renamed.status_code == 200, renamed.text
    sent = client.post(
        "/messages",
        json={"message": "A question about your pin", "pin_id": pin["id"]},
    )
    assert sent.status_code == 200, sent.text

    with db.connect() as conn:
        row = conn.execute(
            """
            SELECT pin_id, to_user_id, to_email, emailed, sender_name
              FROM messages ORDER BY id DESC LIMIT 1
            """
        ).fetchone()
    assert row["pin_id"] == pin["id"]
    assert row["to_user_id"] == owner_id
    assert row["to_email"] == ""
    assert row["emailed"] == 0
    assert row["sender_name"] == "Sender Name"
    assert "A question about your pin" not in (TMP / "mail.log").read_text(
        encoding="utf-8"
    )

    # The sender has no inbox from their own message, and cannot message
    # themselves on a pin they own.
    assert client.get("/messages").json()["threads"] == []
    own = client.post(
        "/pins",
        json={
            "latitude": 10, "longitude": 10, "zoom": 4,
            "title": "Sender's own pin", "tags": ["test"],
        },
    ).json()
    assert client.post(
        "/messages",
        json={"message": "Talking to myself", "pin_id": own["id"]},
    ).status_code == 400
    client.post("/auth/logout")

    assert client.post(
        "/messages",
        json={"message": "Anonymous", "pin_id": pin["id"]},
    ).status_code == 401

    login(client, owner_email)
    inbox = client.get("/messages")
    assert inbox.status_code == 200, inbox.text
    payload = inbox.json()
    assert payload["unread"] == 1
    assert len(payload["threads"]) == 1
    thread = payload["threads"][0]
    assert thread["pin_id"] == pin["id"]
    assert thread["pin_title"] == "A pin to ask about"
    assert thread["other_name"] == "Sender Name"
    assert thread["total"] == 1
    assert thread["has_more"] is False
    message = thread["messages"][0]
    assert message["timestamp"] > 0
    assert "Sender Name" in message["meta_html"]
    assert "A question about your pin" in message["body_html"]
    assert sender_email not in inbox.text
    assert "messagesender" not in inbox.text

    assert client.post(
        f"/messages/threads/{thread['thread_id']}/read"
    ).status_code == 200
    payload = client.get("/messages").json()
    assert payload["unread"] == 0
    assert payload["threads"][0]["messages"][0]["read"] is True

    reply = client.post(
        f"/messages/threads/{thread['thread_id']}/reply",
        json={"message": "The answer to your question"},
    )
    assert reply.status_code == 200, reply.text
    client.post("/auth/logout")

    login(client, sender_email)
    # The original sender cannot reply to a message they sent rather than
    # received.
    assert client.post(
        f"/messages/{message['id']}/reply",
        json={"message": "Not mine to answer"},
    ).status_code == 404
    sender_inbox = client.get("/messages").json()
    assert sender_inbox["unread"] == 1
    sender_thread = sender_inbox["threads"][0]
    assert sender_thread["other_name"] == "Test Person"
    assert sender_thread["pin_title"] == "A pin to ask about"
    assert sender_thread["total"] == 2
    reply_message = sender_thread["messages"][-1]
    assert "Test Person" in reply_message["meta_html"]
    assert "The answer to your question" in reply_message["body_html"]
    assert "The answer to your question" not in (TMP / "mail.log").read_text(
        encoding="utf-8"
    )
    full_thread = client.get(
        f"/messages/threads/{thread['thread_id']}"
    ).json()
    assert full_thread["total"] == 2
    assert full_thread["has_more"] is False
    client.post("/auth/logout")

    # User-to-user messages are not admin contact rows.
    admin_email = "pin-message-admin@example.test"
    register(client, admin_email)
    with db.connect() as conn:
        conn.execute(
            "UPDATE users SET is_admin = 1 WHERE email = ?", (admin_email,)
        )
        conn.commit()
    login(client, admin_email)
    admin_inbox = client.get("/admin/messages").json()
    assert all(
        "A question about your pin" not in row["body"] for row in admin_inbox
    )
    client.post("/auth/logout")


def test_contact_message_checks_and_rate_limit(client):
    client.post("/auth/logout")
    assert client.post("/messages", json={"message": "   "}).status_code == 400
    assert client.post("/messages", json={"message": "x" * 2001}).status_code == 400

    messages._attempts.clear()
    for index in range(3):
        response = client.post("/messages", json={"message": f"Rate test {index}"})
        assert response.status_code == 200, response.text
    assert client.post("/messages", json={"message": "One too many"}).status_code == 429


def test_contact_message_cannot_address_a_private_pin(client):
    with db.connect() as conn:
        owner = conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
        cursor = conn.execute(
            """
            INSERT INTO pins
                (user_id, latitude, longitude, zoom, title, story, story_format, private)
            VALUES (?, 8, 8, 4, 'A private contact pin', '', 'markdown', 1)
            """,
            (owner,),
        )
        private_id = cursor.lastrowid
        conn.commit()
    try:
        register(client, "private-message-sender@example.test")
        login(client, "private-message-sender@example.test")
        response = client.post(
            "/messages",
            json={"message": "Should not arrive", "pin_id": private_id},
        )
        assert response.status_code == 404
        client.post("/auth/logout")
    finally:
        with db.connect() as conn:
            conn.execute("DELETE FROM pins WHERE id = ?", (private_id,))
            conn.commit()


def test_reports_and_admin_actions(client):
    client.post("/auth/logout")
    admin_email = "reports-admin@example.test"
    owner_email = "reports-owner@example.test"
    reporter_email = "reports-reporter@example.test"

    register(client, admin_email)
    with db.connect() as conn:
        conn.execute("UPDATE users SET is_admin = 0")
        conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (admin_email,))
        conn.commit()

    register(client, owner_email)
    auth._attempts.clear()
    login(client, owner_email)
    client.post("/auth/name", json={"name": "Reported Owner"})
    pin = client.post(
        "/pins",
        json={
            "latitude": 11, "longitude": 11, "zoom": 4,
            "title": "Reported pin", "tags": ["test"],
        },
    ).json()
    pin2 = client.post(
        "/pins",
        json={
            "latitude": 12, "longitude": 12, "zoom": 4,
            "title": "Dismissed pin", "tags": ["test"],
        },
    ).json()
    client.post("/auth/logout")

    register(client, reporter_email)
    auth._attempts.clear()
    login(client, reporter_email)
    client.post("/auth/name", json={"name": "Complainant"})
    # Reporting needs an account.
    client.post("/auth/logout")
    assert client.post(
        "/reports", json={"pin_id": pin["id"], "reason": "Anonymous complaint"}
    ).status_code == 401

    login(client, reporter_email)
    reported = client.post(
        "/reports",
        json={"pin_id": pin["id"], "reason": "This pin is abusive"},
    )
    assert reported.status_code == 200, reported.text
    log = (TMP / "mail.log").read_text(encoding="utf-8")
    assert "This pin is abusive" in log
    assert "Complainant" in log
    assert "Reported pin" in log
    assert client.post(
        "/reports", json={"pin_id": pin["id"], "reason": "Again"}
    ).status_code == 400
    assert client.get("/reports").status_code == 403
    client.post("/auth/logout")

    login(client, admin_email)
    reports = client.get("/reports")
    assert reports.status_code == 200, reports.text
    first = reports.json()[0]
    assert first["status"] == "open"
    assert first["pin_title"] == "Reported pin"
    assert first["reporter_name"] == "Complainant"
    assert first["owner_name"] == "Reported Owner"
    assert "This pin is abusive" in first["reason_html"]
    today = __import__("datetime").date.today().isoformat()
    assert len(client.get(f"/reports?start={today}&end={today}").json()) >= 1
    assert client.get("/reports?start=2999-01-01").json() == []

    assert client.post(
        f"/reports/{first['id']}/action", json={"action": "pending"}
    ).status_code == 200
    with db.connect() as conn:
        row = conn.execute(
            "SELECT private, suspended FROM pins WHERE id = ?", (pin["id"],)
        ).fetchone()
        assert row["suspended"] == 1
    assert client.get("/reports").json()[0]["status"] == "pending"
    client.post("/auth/logout")

    login(client, reporter_email)
    reporter_inbox = client.get("/messages").json()
    assert reporter_inbox["unread"] == 1
    assert "being investigated" in reporter_inbox["threads"][0]["messages"][0][
        "body_html"
    ]
    client.post("/auth/logout")
    auth._attempts.clear()
    auth._attempts.clear()
    login(client, owner_email)
    owner_inbox = client.get("/messages").json()
    assert "suspended" in owner_inbox["threads"][0]["messages"][0]["body_html"]
    # The owner cannot undo the suspension by changing privacy.
    assert client.patch(
        f"/pins/{pin['id']}", json={"private": False}
    ).status_code == 403
    owner_view = client.get(f"/pins/{pin['id']}")
    assert owner_view.status_code == 200, owner_view.text
    assert owner_view.json()["suspended"] is True
    client.post("/auth/logout")
    assert client.get(f"/pins/{pin['id']}").status_code == 404

    login(client, admin_email)
    assert client.post(
        f"/reports/{first['id']}/action", json={"action": "upheld"}
    ).status_code == 200
    assert client.get("/reports").json()[0]["status"] == "upheld"
    client.post("/auth/logout")

    login(client, reporter_email)
    reporter_inbox = client.get("/messages").json()
    assert "upheld" in reporter_inbox["threads"][0]["messages"][0]["body_html"]
    client.post("/auth/logout")

    # A separate report is dismissed and the pin stays public.
    login(client, reporter_email)
    second = client.post(
        "/reports",
        json={"pin_id": pin2["id"], "reason": "A mistaken complaint"},
    )
    assert second.status_code == 200, second.text
    client.post("/auth/logout")
    auth._attempts.clear()
    login(client, admin_email)
    report_id = client.get("/reports").json()[0]["id"]
    assert client.post(
        f"/reports/{report_id}/action", json={"action": "dismiss"}
    ).status_code == 200
    with db.connect() as conn:
        row = conn.execute(
            "SELECT suspended FROM pins WHERE id = ?", (pin2["id"],)
        ).fetchone()
        assert row["suspended"] == 0
    client.post("/auth/logout")

    login(client, reporter_email)
    reporter_inbox = client.get("/messages").json()
    assert "dismissed" in reporter_inbox["threads"][0]["messages"][0]["body_html"]
    client.post("/auth/logout")


def test_owner_delete_closes_open_reports(client):
    client.post("/auth/logout")
    admin_email = "delete-report-admin@example.test"
    owner_email = "delete-report-owner@example.test"
    reporter_email = "delete-report-reporter@example.test"

    register(client, admin_email)
    with db.connect() as conn:
        conn.execute("UPDATE users SET is_admin = 0")
        conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (admin_email,))
        conn.commit()

    register(client, owner_email)
    auth._attempts.clear()
    login(client, owner_email)
    client.post("/auth/name", json={"name": "Deleting Owner"})
    pin = client.post(
        "/pins",
        json={
            "latitude": 13, "longitude": 13, "zoom": 4,
            "title": "Pin to delete", "tags": ["test"],
        },
    ).json()
    client.post("/auth/logout")

    register(client, reporter_email)
    auth._attempts.clear()
    login(client, reporter_email)
    client.post("/auth/name", json={"name": "Deletion Reporter"})
    assert client.post(
        "/reports",
        json={"pin_id": pin["id"], "reason": "Needs checking"},
    ).status_code == 200
    client.post("/auth/logout")

    auth._attempts.clear()
    login(client, admin_email)
    admin_report = client.get("/reports").json()[0]
    assert client.post(
        f"/reports/{admin_report['id']}/action", json={"action": "pending"}
    ).status_code == 200
    client.post("/auth/logout")

    auth._attempts.clear()
    login(client, owner_email)
    assert client.get(f"/pins/{pin['id']}").json()["suspended"] is True
    deleted = client.post(f"/pins/{pin['id']}/delete")
    assert deleted.status_code == 200, deleted.text
    assert client.get(f"/pins/{pin['id']}").status_code == 404
    client.post("/auth/logout")

    with db.connect() as conn:
        report = conn.execute(
            "SELECT status, pin_id FROM reports WHERE id = ?",
            (admin_report["id"],),
        ).fetchone()
        assert report["status"] == "dismissed"
        assert report["pin_id"] is None

    auth._attempts.clear()
    login(client, reporter_email)
    inbox = client.get("/messages").json()
    assert inbox["unread"] == 2
    assert "was deleted by its owner" in inbox["threads"][0]["messages"][0][
        "body_html"
    ]
    assert inbox["threads"][0]["other_name"] == "Deleting Owner"
    client.post("/auth/logout")

    auth._attempts.clear()
    login(client, admin_email)
    assert client.get("/reports").json()[0]["status"] == "dismissed"
    client.post("/auth/logout")


def test_admin_can_see_edit_and_delete_any_pin(client):
    client.post("/auth/logout")
    admin_email = "all-pins-admin@example.test"
    owner_email = "all-pins-owner@example.test"

    register(client, admin_email)
    with db.connect() as conn:
        conn.execute("UPDATE users SET is_admin = 0")
        conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (admin_email,))
        conn.commit()

    register(client, owner_email)
    auth._attempts.clear()
    login(client, owner_email)
    public = client.post(
        "/pins",
        json={
            "latitude": 14, "longitude": 14, "zoom": 4,
            "title": "Admin public pin", "tags": ["test"],
        },
    ).json()
    private = client.post(
        "/pins",
        json={
            "latitude": 15, "longitude": 15, "zoom": 4,
            "title": "Admin private pin", "tags": ["test"],
            "private": True,
        },
    ).json()
    suspended = client.post(
        "/pins",
        json={
            "latitude": 16, "longitude": 16, "zoom": 4,
            "title": "Admin suspended pin", "tags": ["test"],
        },
    ).json()
    with db.connect() as conn:
        conn.execute(
            "UPDATE pins SET suspended = 1 WHERE id = ?", (suspended["id"],)
        )
        conn.commit()
    client.post("/auth/logout")

    auth._attempts.clear()
    login(client, admin_email)
    for pin in (public, private, suspended):
        response = client.get(f"/pins/{pin['id']}")
        assert response.status_code == 200, response.text
        assert response.json()["can_edit"] is True
    assert client.get(f"/pins/{suspended['id']}").json()["suspended"] is True

    changed = client.patch(
        f"/pins/{public['id']}", json={"title": "Admin changed this"}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["title"] == "Admin changed this"
    assert changed.json()["can_edit"] is True
    assert client.patch(
        f"/pins/{suspended['id']}", json={"title": "Admin edited suspended"}
    ).status_code == 200

    assert client.post(f"/pins/{private['id']}/delete").status_code == 200
    assert client.get(f"/pins/{private['id']}").status_code == 404
    assert client.post(f"/pins/{suspended['id']}/delete").status_code == 200
    assert client.get(f"/pins/{suspended['id']}").status_code == 404
    client.post("/auth/logout")


def api_token(client, email: str, name: str = "API test") -> str:
    register(client, email)
    login(client, email)
    response = client.post("/auth/tokens", json={"name": name})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token"].startswith("hotm_")
    assert body["scopes"] == ["pins:write"]
    return body["token"]


def api_pin(title: str, latitude: float = 12.3456, longitude: float = 23.4567) -> dict:
    return {
        "title": title,
        "latitude": latitude,
        "longitude": longitude,
        "zoom": 12,
        "story": f"The story of {title}.",
        "tags": ["api_test"],
        "lang": "en",
    }


def test_api_tokens_are_shown_once_and_can_be_revoked(client):
    email = "api-token-once@example.test"
    token = api_token(client, email)
    created = client.post("/auth/tokens", json={"name": "Second tool"})
    assert created.status_code == 201
    assert created.json()["token"] != token

    listing = client.get("/auth/tokens")
    assert listing.status_code == 200
    rows = listing.json()
    assert len(rows) == 2
    assert all("token" not in row for row in rows)
    assert {row["name"] for row in rows} == {"API test", "Second tool"}

    token_row = next(row for row in rows if row["name"] == "Second tool")
    revoked = client.post(f"/auth/tokens/{token_row['id']}/revoke")
    assert revoked.status_code == 200
    assert revoked.json()["ok"] is True

    active = client.get("/auth/tokens")
    assert active.status_code == 200
    assert [row["name"] for row in active.json()] == ["API test"]

    history = client.get("/auth/tokens", params={"include_revoked": "true"})
    assert history.status_code == 200
    assert {row["name"] for row in history.json()} == {"API test", "Second tool"}
    revoked_row = next(row for row in history.json() if row["name"] == "Second tool")
    assert revoked_row["revoked"] is True

    response = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {created.json()['token']}"},
        json=api_pin("Revoked token pin", 12.0, 23.0),
    )
    assert response.status_code == 401


def test_create_pin_requires_a_bearer_token(client):
    response = client.post("/v1/pins", json=api_pin("No token pin", 10.0, 20.0))
    assert response.status_code == 401


def test_create_pin_uses_token_owner_and_scope(client):
    token = api_token(client, "api-owner@example.test")
    response = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {token}"},
        json=api_pin("Owner from token", 10.1, 20.1),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["mine"] is True
    assert body["author"] == "Test Person"
    assert body["tags"] == ["api_test"]
    assert response.headers["location"] == f"/v1/pins/{body['id']}"

    with db.connect() as conn:
        row = conn.execute(
            "SELECT p.user_id, u.email, a.outcome"
            " FROM pins p JOIN users u ON u.id = p.user_id"
            " JOIN api_audit a ON a.pin_id = p.id"
            " WHERE p.id = ?",
            (body["id"],),
        ).fetchone()
    assert row["email"] == "api-owner@example.test"
    assert row["outcome"] == "created"


def test_update_pin_with_token(client):
    token = api_token(client, "api-update@example.test")
    created = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {token}"},
        json=api_pin("Token update pin", 10.4, 20.4),
    )
    assert created.status_code == 201, created.text
    pin_id = created.json()["id"]

    updated = client.patch(
        f"/v1/pins/{pin_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "source": "Wikipedia",
            "sources": [{
                "name": "Wikipedia (CC BY-SA 4.0)",
                "url": "https://en.wikipedia.org/wiki/Mount_Everest",
            }],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["source"] == "Wikipedia"
    assert updated.json()["sources"][0]["name"] == "Wikipedia (CC BY-SA 4.0)"

    with db.connect() as conn:
        audit = conn.execute(
            "SELECT action, outcome FROM api_audit WHERE pin_id = ?"
            " ORDER BY id DESC LIMIT 1",
            (pin_id,),
        ).fetchone()
    assert audit["action"] == "update_pin"
    assert audit["outcome"] == "updated"

    other = api_token(client, "api-update-other@example.test")
    denied = client.patch(
        f"/v1/pins/{pin_id}",
        headers={"Authorization": f"Bearer {other}"},
        json={"title": "Not mine"},
    )
    assert denied.status_code == 403

    other_pin = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {other}"},
        json=api_pin("Another owner's pin", 10.5, 20.5),
    ).json()
    with db.connect() as conn:
        conn.execute(
            "UPDATE users SET is_admin = 1 WHERE email = ?",
            ("api-update@example.test",),
        )
        conn.commit()
    as_admin = client.patch(
        f"/v1/pins/{other_pin['id']}",
        headers={"Authorization": f"Bearer {token}"},
        json={"title": "Admin token override"},
    )
    assert as_admin.status_code == 200, as_admin.text
    assert as_admin.json()["title"] == "Admin token override"

    assert client.patch(
        f"/v1/pins/{pin_id}", json={"title": "No token"}
    ).status_code == 401


def test_api_created_pin_has_api_origin_and_ui_pin_has_ui_origin(client):
    token = api_token(client, "origin-channel@example.test")
    created_api = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {token}"},
        json=api_pin("Origin API pin", 13.1111, 23.1111),
    )
    assert created_api.status_code == 201, created_api.text
    api_id = created_api.json()["id"]
    assert created_api.json()["origin"] == "api"
    assert client.get(f"/public/pins/{api_id}").json()["origin"] == "api"

    email = "origin-ui@example.test"
    register(client, email)
    login(client, email)
    ui_pin = client.post(
        "/pins",
        json={
            "latitude": 13.2222, "longitude": 23.2222, "zoom": 12,
            "title": "Origin UI pin", "tags": ["test"],
        },
    )
    assert ui_pin.status_code == 201, ui_pin.text
    assert ui_pin.json()["origin"] == "ui"
    assert client.get(f"/pins/{ui_pin.json()['id']}").json()["origin"] == "ui"


def test_origin_cannot_be_set_by_the_client(client):
    token = api_token(client, "origin-readonly@example.test")
    payload = api_pin("Origin readonly pin", 13.3333, 23.3333)
    payload["origin"] = "api"
    response = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert response.status_code == 422, response.text


def test_create_pin_rejects_wrong_scope_and_unverified_account(client):
    email = "api-scope@example.test"
    token = api_token(client, email)
    with db.connect() as conn:
        user = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        conn.execute(
            "UPDATE api_tokens SET scopes = 'pins:delete' WHERE user_id = ? AND revoked_at IS NULL",
            (user["id"],),
        )
        conn.commit()
    response = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {token}"},
        json=api_pin("Wrong scope", 10.2, 20.2),
    )
    assert response.status_code == 403

    with db.connect() as conn:
        conn.execute("UPDATE users SET email_verified = 0 WHERE id = ?", (user["id"],))
        conn.execute(
            "UPDATE api_tokens SET scopes = 'pins:write' WHERE user_id = ? AND revoked_at IS NULL",
            (user["id"],),
        )
        conn.commit()
    response = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {token}"},
        json=api_pin("Unverified", 10.3, 20.3),
    )
    assert response.status_code == 403


def test_identical_retry_returns_the_existing_pin(client):
    token = api_token(client, "api-retry@example.test")
    payload = api_pin("Retry pin", 11.1111, 21.1111)
    headers = {"Authorization": f"Bearer {token}"}
    first = client.post("/v1/pins", headers=headers, json=payload)
    assert first.status_code == 201, first.text
    pin = first.json()

    # A tiny coordinate change is the same drop point; the details match.
    retry_payload = dict(payload)
    retry_payload["latitude"] = 11.1111005
    retry_payload["longitude"] = 21.1111005
    second = client.post("/v1/pins", headers=headers, json=retry_payload)
    assert second.status_code == 200, second.text
    assert second.json()["id"] == pin["id"]

    with db.connect() as conn:
        count = conn.execute(
            "SELECT count(*) FROM pins WHERE title = 'Retry pin'"
        ).fetchone()[0]
    assert count == 1


def test_same_owner_different_details_is_a_conflict(client):
    token = api_token(client, "api-conflict@example.test")
    headers = {"Authorization": f"Bearer {token}"}
    first = client.post("/v1/pins", headers=headers, json=api_pin("Conflict pin", 11.2222, 21.2222))
    assert first.status_code == 201, first.text
    pin = first.json()

    changed = api_pin("Conflict pin changed", 11.2222, 21.2222)
    response = client.post("/v1/pins", headers=headers, json=changed)
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "location_conflict"
    assert detail["existing_pin_id"] == pin["id"]
    assert detail["existing_title"] == "Conflict pin"
    assert detail["distance_m"] == 0.0
    assert "conflict_id" not in detail

    with db.connect() as conn:
        count = conn.execute("SELECT count(*) FROM pin_conflicts").fetchone()[0]
    assert count == 0


def test_same_owner_can_add_another_near_duplicate(client):
    token = api_token(client, "api-force-duplicate@example.test")
    headers = {"Authorization": f"Bearer {token}"}
    first = client.post(
        "/v1/pins", headers=headers, json=api_pin("Near pin", 11.6666, 21.6666)
    )
    assert first.status_code == 201, first.text
    changed = api_pin("Near pin two", 11.6666, 21.6666)
    changed["allow_near_duplicate"] = True
    second = client.post("/v1/pins", headers=headers, json=changed)
    assert second.status_code == 201, second.text
    assert second.json()["id"] != first.json()["id"]

    with db.connect() as conn:
        count = conn.execute(
            "SELECT count(*) FROM pins WHERE title IN ('Near pin', 'Near pin two')"
        ).fetchone()[0]
    assert count == 2


def test_session_check_reports_near_duplicate(client):
    email = "session-near@example.test"
    register(client, email)
    login(client, email)
    first = client.post(
        "/pins",
        json={
            "latitude": 11.7777, "longitude": 21.7777, "zoom": 12,
            "title": "Session near pin", "tags": ["test"],
        },
    )
    assert first.status_code == 201, first.text
    for title, expected in (
        ("Session near pin", "duplicate"),
        ("Session near changed", "near_duplicate"),
    ):
        response = client.post(
            "/pins/check",
            json={
                "latitude": 11.7777, "longitude": 21.7777, "zoom": 12,
                "title": title, "tags": ["test"],
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body[expected] is True
        assert body["existing_pin_id"] == first.json()["id"]
    client.post(f"/pins/{first.json()['id']}/delete")


def test_other_owner_at_the_same_place_is_allowed(client):
    first_token = api_token(client, "api-other-a@example.test")
    first = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {first_token}"},
        json=api_pin("Other owner pin", 11.3333, 21.3333),
    )
    assert first.status_code == 201, first.text

    second_token = api_token(client, "api-other-b@example.test")
    response = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {second_token}"},
        json=api_pin("Intruder pin", 11.3333, 21.3333),
    )
    assert response.status_code == 201, response.text
    assert response.json()["title"] == "Intruder pin"

    with db.connect() as conn:
        count = conn.execute("SELECT count(*) FROM pin_conflicts").fetchone()[0]
    assert count == 0


def test_other_owner_private_pin_does_not_block_or_leak(client):
    first_token = api_token(client, "api-private-a@example.test")
    payload = api_pin("Private pin", 11.4444, 21.4444)
    payload["private"] = True
    first = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {first_token}"},
        json=payload,
    )
    assert first.status_code == 201, first.text

    second_token = api_token(client, "api-private-b@example.test")
    response = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {second_token}"},
        json=api_pin("Public beside private", 11.4444, 21.4444),
    )
    assert response.status_code == 201, response.text
    assert response.json()["title"] == "Public beside private"


def test_token_creation_rejects_a_foreign_origin(client):
    register(client, "api-origin@example.test")
    response = client.post(
        "/auth/tokens",
        headers={"Origin": "https://evil.example"},
        json={"name": "Bad origin"},
    )
    assert response.status_code == 403


def test_expired_token_is_rejected(client):
    token = api_token(client, "api-expired@example.test")
    with db.connect() as conn:
        conn.execute(
            "UPDATE api_tokens SET expires_at = datetime('now', '-1 day')"
            " WHERE name = 'API test' AND revoked_at IS NULL"
        )
        conn.commit()
    response = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {token}"},
        json=api_pin("Expired token pin", 10.9, 20.9),
    )
    assert response.status_code == 401


def test_admin_can_read_the_conflict_queue(client):
    token = api_token(client, "api-confqueue@example.test")
    headers = {"Authorization": f"Bearer {token}"}
    first = client.post("/v1/pins", headers=headers, json=api_pin("Queued pin", 11.5555, 21.5555))
    assert first.status_code == 201, first.text
    with db.connect() as conn:
        user_id = conn.execute(
            "SELECT id FROM users WHERE email = ?", ("api-confqueue@example.test",)
        ).fetchone()["id"]
        cursor = conn.execute(
            "INSERT INTO pin_conflicts"
            " (user_id, latitude, longitude, existing_pin_id, same_owner,"
            "  reason, candidate_json) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (
                user_id, 11.5555, 21.5555, first.json()["id"],
                "location_conflict", json.dumps({"title": "Queued pin changed"}),
            ),
        )
        conflict_id = cursor.lastrowid
        conn.commit()

    admin_email = "api-confqueue-admin@example.test"
    register(client, admin_email)
    with db.connect() as conn:
        conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (admin_email,))
        conn.commit()
    login(client, admin_email)
    response = client.get("/admin/pin-conflicts")
    assert response.status_code == 200, response.text
    rows = response.json()
    assert any(row["id"] == conflict_id for row in rows)
    row = next(row for row in rows if row["id"] == conflict_id)
    assert row["candidate"]["title"] == "Queued pin changed"
    assert row["same_owner"] == 1


def test_preview_validates_without_creating(client):
    token = api_token(client, "api-preview@example.test")
    headers = {"Authorization": f"Bearer {token}"}
    payload = api_pin("Preview pin", 12.7777, 22.7777)
    response = client.post("/v1/pins/preview", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["dry_run"] is True
    assert body["valid"] is True
    assert body["duplicate"] is False
    assert body["pin"]["title"] == "Preview pin"

    with db.connect() as conn:
        count = conn.execute(
            "SELECT count(*) FROM pins WHERE title = 'Preview pin'"
        ).fetchone()[0]
    assert count == 0


def test_preview_reports_duplicate_and_conflict_without_writing(client):
    token = api_token(client, "api-preview-existing@example.test")
    headers = {"Authorization": f"Bearer {token}"}
    payload = api_pin("Preview existing", 12.8888, 22.8888)
    created = client.post("/v1/pins", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    existing_id = created.json()["id"]

    duplicate = client.post("/v1/pins/preview", headers=headers, json=payload)
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["duplicate"] is True
    assert duplicate.json()["existing_pin_id"] == existing_id

    changed = api_pin("Preview changed", 12.8888, 22.8888)
    conflict = client.post("/v1/pins/preview", headers=headers, json=changed)
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["detail"]["existing_pin_id"] == existing_id
    assert conflict.json()["detail"]["existing_title"] == "Preview existing"
    assert "conflict_id" not in conflict.json()["detail"]


def test_create_rejects_unknown_fields(client):
    token = api_token(client, "api-extra-field@example.test")
    payload = api_pin("Extra field pin", 12.6666, 22.6666)
    payload["user_id"] = 1
    response = client.post(
        "/v1/pins",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert response.status_code == 422, response.text
    with db.connect() as conn:
        count = conn.execute(
            "SELECT count(*) FROM pins WHERE title = 'Extra field pin'"
        ).fetchone()[0]
    assert count == 0
