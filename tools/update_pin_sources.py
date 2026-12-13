#!/usr/bin/env python3
"""Add source attribution to existing pins, one partial update per pin.

The updater prefers a personal access token: set `HOTM_API_TOKEN` (or pass
`--token`) and it sends one `PATCH /v1/pins/{id}` per pin with Bearer auth. If
no token is supplied it falls back to the owner's signed-in session and
`PATCH /pins/{id}`. The stories, tags and positions are left untouched.

A source can be a named link (`{"name": "Wikipedia (CC BY-SA 4.0)", "url": ...}`),
a bare URL, or a comma-separated string of URLs. The script turns a single
`source` URL into a one-link `sources` list, so the viewer can show it as a
clickable attribution.

Inputs

- `--created` is a report written by `tools/import_pins.py` (for example
  `various/peaks.json`). It supplies the numeric ids returned by the creates.
- `--updates` is the JSON array of pin payloads (for example
  `various/peaks2.json`). Each item needs a matching `title` and the new
  `source`; other fields are ignored.

Every title must match exactly, and every update is validated before the first
request. `--dry-run` checks the files and prints the plan without contacting
the API. Run with `--limit 1` first once the API has been deployed, then run
the full list.

With a token there is no email or password prompt. In session mode the
password is asked for with getpass and is never written to the report or to
shell history. The report contains ids, titles, sources and statuses only.

Examples

    python3 tools/update_pin_sources.py \
        --created various/peaks.json \
        --updates various/peaks2.json \
        --email you@example.com --dry-run

    python3 tools/update_pin_sources.py \
        --created various/peaks.json \
        --updates various/peaks2.json \
        --email you@example.com --limit 1
"""
from __future__ import annotations

import argparse
import getpass
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_API = os.environ.get("HOTM_API_URL", "https://hotm-api.eclecity.net")
SOURCE_MAX = 500
SOURCE_COUNT_MAX = 8
USER_AGENT = "hotm-source-update/1"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_json(path: str):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except OSError as error:
        raise SystemExit(f"Cannot read {path}: {error}") from error
    except json.JSONDecodeError as error:
        raise SystemExit(f"{path} is not valid JSON: {error}") from error


def source_label(url: str) -> str:
    """A readable name for a bare source URL."""
    host = (urlparse(url).hostname or "").lower()
    if host.endswith("wikipedia.org"):
        return "Wikipedia (CC BY-SA 4.0)"
    if host.endswith("worldbank.org"):
        return "World Bank"
    if host == "github.com":
        return "GitHub"
    return host or "Source"


def normalise_sources(value, fallback_source: str) -> list[dict]:
    """Accept objects, URLs or a comma-separated string, and fill a list."""
    if value is None:
        value = []
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",") if part.strip()]
    if not isinstance(value, list):
        raise SystemExit("sources must be an array or a comma-separated string.")
    sources: list[dict] = []
    seen: set[str] = set()
    for item in value:
        if isinstance(item, str):
            item = {"name": source_label(item), "url": item}
        if not isinstance(item, dict):
            raise SystemExit("each source must be an object or a URL string.")
        name = str(item.get("name") or "").strip()
        url = str(item.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            raise SystemExit(f"source URL must start with http:// or https://: {url}")
        if not name:
            name = source_label(url)
        if url in seen:
            continue
        seen.add(url)
        sources.append({"name": name, "url": url})
    if not sources and fallback_source.startswith(("http://", "https://")):
        sources = [{"name": source_label(fallback_source), "url": fallback_source}]
    if len(sources) > SOURCE_COUNT_MAX:
        raise SystemExit(f"at most {SOURCE_COUNT_MAX} sources are allowed per pin.")
    return sources


def load_created(path: str) -> list[dict]:
    """Read the successful creates from an import_pins.py report."""
    data = load_json(path)
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        raise SystemExit(f"{path} does not look like an import report (no results array).")
    created: list[dict] = []
    for item in results:
        if not isinstance(item, dict) or item.get("status") not in (200, 201):
            continue
        body = item.get("body")
        if not isinstance(body, dict) or not isinstance(body.get("id"), int):
            continue
        title = body.get("title") or item.get("title")
        if isinstance(title, str) and title.strip():
            created.append({"id": body["id"], "title": title.strip()})
    if not created:
        raise SystemExit(f"{path} contains no successful creates with ids.")
    return created


def load_updates(path: str) -> list[dict]:
    """Read a JSON array, or an object with a pins array, of source updates."""
    data = load_json(path)
    if isinstance(data, dict) and isinstance(data.get("pins"), list):
        data = data["pins"]
    if not isinstance(data, list):
        raise SystemExit("The updates file must be a JSON array, or an object with a pins array.")
    updates: list[dict] = []
    for index, item in enumerate(data, 1):
        if not isinstance(item, dict):
            raise SystemExit(f"Update {index} is not an object.")
        title = item.get("title")
        source = item.get("source")
        if not isinstance(title, str) or not title.strip():
            raise SystemExit(f"Update {index} has no title.")
        source = source.strip() if isinstance(source, str) else ""
        if len(source) > SOURCE_MAX:
            raise SystemExit(
                f"Update {index} ({title}) has a source longer than {SOURCE_MAX} characters."
            )
        sources = normalise_sources(item.get("sources"), source)
        if not source and sources:
            source = "; ".join(f"{entry['name']}: {entry['url']}" for entry in sources)
        if not source:
            raise SystemExit(f"Update {index} ({title}) has neither source nor sources.")
        updates.append({"title": title.strip(), "source": source, "sources": sources})
    if not updates:
        raise SystemExit("The updates file is empty.")
    return updates


def build_plan(created: list[dict], updates: list[dict]) -> list[dict]:
    """Match the created ids to the source values and links by exact title."""
    by_title: dict[str, dict] = {}
    for item in updates:
        if item["title"] in by_title:
            raise SystemExit(f"The updates file contains the title twice: {item['title']}")
        by_title[item["title"]] = item

    created_titles = {item["title"] for item in created}
    update_titles = set(by_title)
    missing = sorted(created_titles - update_titles)
    extra = sorted(update_titles - created_titles)
    if missing or extra:
        lines = ["The two files do not describe the same pins."]
        if missing:
            lines.append("Missing from updates: " + ", ".join(missing[:10]))
        if extra:
            lines.append("Not in the create report: " + ", ".join(extra[:10]))
        raise SystemExit("\n".join(lines))

    plan = [
        {
            "id": item["id"],
            "title": item["title"],
            "source": by_title[item["title"]]["source"],
            "sources": by_title[item["title"]]["sources"],
        }
        for item in created
    ]
    if len({item["id"] for item in plan}) != len(plan):
        raise SystemExit("The create report contains the same pin id twice.")
    return plan


def json_body(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def request_json(
    opener: urllib.request.OpenerDirector,
    method: str,
    url: str,
    payload: dict | None = None,
    token: str = "",
) -> tuple[int, object, dict]:
    data = None
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(request, timeout=30) as response:
            return response.status, json_body(response.read().decode("utf-8")), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, json_body(error.read().decode("utf-8")), dict(error.headers)
    except urllib.error.URLError as error:
        return 0, {"error": str(error.reason)}, {}


def check_source_supported(opener: urllib.request.OpenerDirector, api: str) -> None:
    """Refuse to run against an API that would ignore the source field."""
    status, body, _headers = request_json(opener, "GET", api + "/openapi.json")
    if status != 200 or not isinstance(body, dict):
        raise SystemExit(f"Cannot read the API schema at {api}/openapi.json (HTTP {status}).")
    schemas = body.get("components", {}).get("schemas", {})
    fields = schemas.get("PinUpdate", {}).get("properties", {})
    paths = body.get("paths", {})
    token_route = paths.get("/v1/pins/{pin_id}", {}).get("patch")
    if "source" not in fields or "sources" not in fields or token_route is None:
        raise SystemExit(
            "This API does not expose the token update route and the `source`/`sources` "
            "fields yet. Deploy and restart the API, then check that `PATCH "
            f"/v1/pins/{{id}}` and both fields appear in {api}/openapi.json."
        )


def login(opener: urllib.request.OpenerDirector, api: str, email: str, password: str) -> None:
    status, body, _headers = request_json(
        opener, "POST", api + "/auth/login", {"email": email, "password": password}
    )
    if status == 200 and isinstance(body, dict):
        name = body.get("name") or body.get("username") or email
        print(f"Signed in as {name} ({body.get('email', email)})")
        return
    detail = body.get("detail") if isinstance(body, dict) else body
    if status == 403 and detail == "email_not_verified":
        raise SystemExit("That account's email address has not been verified.")
    raise SystemExit(f"Sign-in failed (HTTP {status}): {detail}")


def patch_source(
    opener: urllib.request.OpenerDirector,
    api: str,
    pin_id: int,
    source: str,
    sources: list[dict],
    retries: int,
    token: str,
) -> tuple[int, object, dict]:
    """Update one pin, retrying transient failures but not 4xx answers."""
    path = f"{api}/v1/pins/{pin_id}" if token else f"{api}/pins/{pin_id}"
    last = (0, {"error": "not attempted"}, {})
    for attempt in range(retries + 1):
        status, body, headers = request_json(
            opener,
            "PATCH",
            path,
            {"source": source, "sources": sources},
            token,
        )
        last = (status, body, headers)
        if status in (200, 201):
            return last
        transient = status == 0 or status == 429 or status >= 500
        if transient and attempt < retries:
            wait = headers.get("Retry-After")
            try:
                seconds = max(1, int(wait)) if wait else 2 * (attempt + 1)
            except (TypeError, ValueError):
                seconds = 2 * (attempt + 1)
            print(f"    transient HTTP {status}; retrying in {seconds}s", file=sys.stderr)
            time.sleep(seconds)
            continue
        return last
    return last


def write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(f"Report: {path}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Apply source attribution to existing pins through the owner's session."
    )
    parser.add_argument("--created", required=True, help="import_pins.py report with pin ids")
    parser.add_argument("--updates", required=True, help="JSON array of {title, source} objects")
    parser.add_argument("--api", default=DEFAULT_API)
    parser.add_argument(
        "--token", default=os.environ.get("HOTM_API_TOKEN", ""),
        help="Bearer token; omit to use the owner session instead",
    )
    parser.add_argument("--email", default=os.environ.get("HOTM_EMAIL", ""))
    parser.add_argument("--dry-run", action="store_true", help="validate and print the plan only")
    parser.add_argument("--limit", type=int, default=0, help="only update the first N pins")
    parser.add_argument("--delay", type=float, default=0.25, help="seconds between updates")
    parser.add_argument("--retries", type=int, default=2, help="retries for transient failures")
    parser.add_argument("--report-out", help="where to write the JSON report")
    args = parser.parse_args()

    api = args.api.rstrip("/")
    plan = build_plan(load_created(args.created), load_updates(args.updates))
    if args.limit > 0:
        plan = plan[: args.limit]
    report_path = Path(
        args.report_out
        or Path(args.updates).with_name(Path(args.updates).stem + "-source-report.json")
    )

    print(f"API: {api}")
    print(f"{len(plan)} pin update(s) planned")
    for item in plan[:5]:
        labels = ", ".join(entry["name"] for entry in item["sources"]) or item["source"]
        print(f"  {item['id']}: {item['title']} -> {labels}")
    if len(plan) > 5:
        print(f"  ... and {len(plan) - 5} more")

    if args.dry_run:
        print("Dry run: no API contact, no pins changed.")
        return 0

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    check_source_supported(opener, api)

    token = args.token.strip()
    if token:
        if not token.startswith("hotm_"):
            raise SystemExit("That does not look like a Here On The Map token.")
        print("Using the Bearer token; no email or password needed.")
        auth_mode = "token"
    else:
        email = args.email.strip() or input("Account email: ").strip()
        if not email:
            raise SystemExit("An account email is required without a token.")
        password = getpass.getpass(f"Password for {email}: ")
        if not password:
            raise SystemExit("A password is required.")
        login(opener, api, email, password)
        auth_mode = "session"

    started = now()
    results: list[dict] = []
    failures = 0
    updated = 0
    try:
        for index, item in enumerate(plan, 1):
            status, body, _headers = patch_source(
                opener, api, item["id"], item["source"], item["sources"],
                max(0, args.retries), token,
            )
            stored = body.get("source") if isinstance(body, dict) else None
            stored_sources = body.get("sources") if isinstance(body, dict) else None
            ok = (
                status in (200, 201)
                and stored == item["source"]
                and stored_sources == item["sources"]
            )
            if ok:
                updated += 1
                print(f"[{index}/{len(plan)}] {status} {item['id']} {item['title']}")
            else:
                failures += 1
                detail = body.get("detail") if isinstance(body, dict) else body
                if status in (401, 403):
                    print(f"[{index}/{len(plan)}] {status} AUTH FAILED: {detail}", file=sys.stderr)
                else:
                    print(
                        f"[{index}/{len(plan)}] {status} FAILED {item['id']} "
                        f"{item['title']} :: {detail}",
                        file=sys.stderr,
                    )
            results.append(
                {
                    "id": item["id"],
                    "title": item["title"],
                    "source": item["source"],
                    "sources": item["sources"],
                    "status": status,
                    "stored": stored,
                    "stored_sources": stored_sources,
                    "ok": ok,
                }
            )
            if status in (401, 403):
                print("Authentication failed; stopping. Sign in again and resume with --limit.", file=sys.stderr)
                break
            if args.delay > 0 and index < len(plan):
                time.sleep(args.delay)
    except KeyboardInterrupt:
        print("\nInterrupted; writing the partial report.", file=sys.stderr)
    finally:
        write_report(
            report_path,
            {
                "api": api,
                "auth": auth_mode,
                "started_at": started,
                "finished_at": now(),
                "count": len(plan),
                "updated": updated,
                "failures": failures,
                "results": results,
            },
        )

    print(f"Done: {updated} updated, {failures} failed, {len(plan)} planned.")
    return 1 if failures or len(results) < len(plan) else 0


if __name__ == "__main__":
    raise SystemExit(main())
