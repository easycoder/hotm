#!/usr/bin/env python3
"""A tiny interactive client for the public Here On The Map API.

It asks for a zoom band, optional tags, an optional named area and a limit,
prints the matching pin ids and names, then reads one pin in full. Tags may be
negated, for example "store,-country"; a named area is "country=Italy" or
"country=Italy,state=Tuscany". The API must be running; the default address is
the local development one. The reference page documents the radius, date and
sort filters too.

    python3 public_api_demo.py
    python3 public_api_demo.py --api https://hotm-api.eclecity.net
    python3 public_api_demo.py --min-zoom 4 --max-zoom 5 --tags country --limit 5

Every option left out is asked for at the terminal, so the first form is the
one to run by hand.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

MAX_LIMIT = 1000


def request_json(url: str) -> dict:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "hotm-public-api-demo/1.0",
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        raise SystemExit(f"The API answered {error.code} for {url}:\n{body}") from error
    except URLError as error:
        raise SystemExit(
            f"Could not reach {url}: {error.reason}\n"
            "Is the API running? See api/README.md."
        ) from error
    except json.JSONDecodeError as error:
        raise SystemExit(f"The API did not return JSON from {url}: {error}") from error


def ask(question: str, default: str = "") -> str:
    suffix = f" [{default}]" if default != "" else ""
    try:
        answer = input(f"{question}{suffix}: ").strip()
    except EOFError:
        print()
        answer = ""
    return answer or default


def ask_int(question: str, default: int, low: int, high: int) -> int:
    while True:
        raw = ask(f"{question} ({low}-{high})", str(default))
        try:
            value = int(raw)
        except ValueError:
            print(f"  Please enter a whole number from {low} to {high}.")
            continue
        if low <= value <= high:
            return value
        print(f"  Please enter a whole number from {low} to {high}.")


def ask_limit() -> int | None:
    while True:
        raw = ask(f"Maximum pins to list (blank for all, up to {MAX_LIMIT})", "")
        if not raw:
            return None
        try:
            value = int(raw)
        except ValueError:
            print(f"  Please enter a whole number from 1 to {MAX_LIMIT}, or leave it blank.")
            continue
        if 1 <= value <= MAX_LIMIT:
            return value
        print(f"  Please enter a whole number from 1 to {MAX_LIMIT}, or leave it blank.")


def print_detail(pin: dict) -> None:
    print()
    print("=" * 72)
    print(f"{pin['title']} — pin #{pin['id']}")
    print("=" * 72)
    print(f"Author:   {pin['author'] or '(unattributed)'}")
    print(f"Zoom:     {pin['zoom']}")
    print(f"Location: {pin['latitude']}, {pin['longitude']}")
    print(f"Language: {pin['lang']}")
    print(f"Tags:     {', '.join(pin['tags']) or '(none)'}")
    print(f"Created:  {pin['created_at']}")
    print(f"Updated:  {pin['updated_at']}")
    print()
    print("Story (Markdown)")
    print("-" * 72)
    story = (pin.get("story") or "").strip()
    print(story if story else "(no story)")
    print()
    print("Rows")
    print("-" * 72)
    rows = pin.get("rows") or []
    if not rows:
        print("  (none)")
    for number, row in enumerate(rows, 1):
        kind = row.get("format", "?")
        if kind == "text":
            text = row.get("markdown", "")
        elif kind.startswith("heading"):
            text = row.get("text", "")
        elif kind == "image":
            text = (
                f"image {row.get('src', '')} (alt: {row.get('alt', '') or 'none'}, "
                f"layout: {row.get('layout') or 'full'}, "
                f"width: {row.get('width') or 100}%)"
            )
            if row.get("markdown"):
                text += f"\n{row['markdown']}"
        else:
            text = json.dumps(row, ensure_ascii=False)
        text = text.replace("\n", "\n      ")
        print(f"  {number:>2}. [{kind}] {text}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ask the Here On The Map public API a few questions."
    )
    parser.add_argument(
        "--api",
        default=os.environ.get("HOTM_API", "http://localhost:8000"),
        help="API base URL (default: %(default)s)",
    )
    parser.add_argument("--min-zoom", type=int, help="lowest pin zoom, inclusive")
    parser.add_argument("--max-zoom", type=int, help="first pin zoom to leave out")
    parser.add_argument("--tags", help="comma-separated tags; any one matches")
    parser.add_argument(
        "--area",
        help="named area filters, e.g. country=Italy or country=Italy,state=Tuscany",
    )
    parser.add_argument("--limit", type=int, help=f"how many pins, up to {MAX_LIMIT}")
    parser.add_argument("--pin", type=int, help="read this pin id instead of asking")
    args = parser.parse_args()

    api = args.api.rstrip("/")
    min_zoom = (
        args.min_zoom
        if args.min_zoom is not None
        else ask_int("Lowest pin zoom (at or above)", 0, 0, 22)
    )
    max_zoom = (
        args.max_zoom
        if args.max_zoom is not None
        else ask_int("First pin zoom to leave out (below)", 23, 1, 23)
    )
    if max_zoom <= min_zoom:
        print("The upper zoom must be greater than the lower zoom.")
        return 2

    if args.tags is not None:
        tags = args.tags
    else:
        tags = ask("Tags, comma-separated (use -tag to exclude; blank for any)", "")
    tags = ",".join(part.strip() for part in tags.split(",") if part.strip())

    if args.area is not None:
        area = args.area
    else:
        area = ask("Named area, e.g. country=Italy (blank for any)", "")
    area_params: dict[str, str] = {}
    for part in area.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            print("An area filter looks like country=Italy.")
            return 2
        key, value = part.split("=", 1)
        key, value = key.strip().lower(), value.strip()
        if not key or not value:
            print("An area filter needs a level and a name, like country=Italy.")
            return 2
        if key in {
            "min_zoom", "max_zoom", "tags", "limit", "offset", "sort",
            "near_lat", "near_lng", "radius_m", "radius_km",
        }:
            print(f"{key} is a search parameter, not an area level.")
            return 2
        area_params[key] = value

    if args.limit is not None:
        limit = args.limit
        if not 1 <= limit <= MAX_LIMIT:
            print(f"The limit must be from 1 to {MAX_LIMIT}.")
            return 2
    else:
        limit = ask_limit()

    params: dict[str, int | str] = {"min_zoom": min_zoom, "max_zoom": max_zoom}
    if tags:
        params["tags"] = tags
    params.update(area_params)
    if limit is not None:
        params["limit"] = limit
    url = f"{api}/public/pins?{urlencode(params)}"

    print()
    print(f"GET {url}")
    listing = request_json(url)
    pins = listing["pins"]
    total = listing["total"]

    description = f"at zoom {min_zoom} up to (but not including) {max_zoom}"
    if tags:
        description += f" tagged {tags}"
    if area_params:
        description += " in " + ", ".join(
            f"{key}={value}" for key, value in area_params.items()
        )
    word = "pin" if total == 1 else "pins"
    print(f"\n{total} {word} {description}.")
    if len(pins) < total:
        print(f"Showing {len(pins)}; raise --limit to see the rest.")
    print()
    if not pins:
        print("No pins matched.")
        return 0
    for pin in pins:
        print(f"  #{pin['id']:<5} {pin['title']}")

    raw_pin = (
        str(args.pin)
        if args.pin is not None
        else ask("Pin id to read in full", str(pins[0]["id"]))
    )
    try:
        selected = int(raw_pin)
    except ValueError:
        print("That is not a pin id.")
        return 2

    detail_url = f"{api}/public/pins/{selected}"
    print(f"\nGET {detail_url}")
    print_detail(request_json(detail_url))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        sys.exit(130)
