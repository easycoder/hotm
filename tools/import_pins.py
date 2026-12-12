#!/usr/bin/env python3
"""Send a JSON list of pins to the Here On The Map write API.

Each item becomes one POST. `--dry-run` uses the preview endpoint, which
validates and checks the same-place guard without writing. The runner is
sequential and retries 429 responses with Retry-After, so it does not require
any third-party Python packages.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request


def load_pins(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if isinstance(data, dict) and isinstance(data.get("pins"), list):
        data = data["pins"]
    if not isinstance(data, list):
        raise SystemExit("Input must be a JSON array, or an object with a 'pins' array.")
    for index, item in enumerate(data, 1):
        if not isinstance(item, dict):
            raise SystemExit(f"Item {index} is not an object.")
        missing = [key for key in ("title", "latitude", "longitude", "zoom", "tags") if key not in item]
        if missing:
            raise SystemExit(f"Item {index} is missing: {', '.join(missing)}")
    return data


def post(api: str, token: str, path: str, payload: dict, retries: int) -> tuple[int, dict | str, dict]:
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    for attempt in range(retries + 1):
        req = urllib.request.Request(api + path, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                body = response.read().decode("utf-8")
                return response.status, _json(body), dict(response.headers)
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8")
            if error.code == 429 and attempt < retries:
                wait = error.headers.get("Retry-After", "2")
                try:
                    seconds = max(1, int(wait))
                except ValueError:
                    seconds = 2
                print(f"  rate limited; waiting {seconds}s", file=sys.stderr)
                time.sleep(seconds)
                continue
            return error.code, _json(body), dict(error.headers)
        except urllib.error.URLError as error:
            return 0, str(error.reason), {}
    return 0, "exhausted retries", {}


def _json(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="JSON file containing an array of pin objects")
    parser.add_argument("--api", default=os.environ.get("HOTM_API_URL", "https://hotm-api.eclecity.net"))
    parser.add_argument("--token", default=os.environ.get("HOTM_API_TOKEN", ""))
    parser.add_argument("--dry-run", action="store_true", help="preview only; create nothing")
    parser.add_argument("--delay", type=float, default=0.6, help="seconds between requests")
    parser.add_argument("--limit", type=int, default=0, help="only send the first N pins")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--report", help="write a JSON report to this path")
    args = parser.parse_args()

    if not args.token:
        print("Set HOTM_API_TOKEN or pass --token.", file=sys.stderr)
        return 2
    pins = load_pins(args.input)
    if args.limit > 0:
        pins = pins[: args.limit]
    api = args.api.rstrip("/")
    path = "/v1/pins/preview" if args.dry_run else "/v1/pins"
    results = []
    failures = 0
    for index, pin in enumerate(pins, 1):
        status, body, _headers = post(api, args.token, path, pin, args.retries)
        title = pin.get("title", "")
        if status in (200, 201):
            detail = body if isinstance(body, dict) else {}
            if args.dry_run:
                state = "duplicate" if detail.get("duplicate") else "ok"
                print(f"[{index}/{len(pins)}] {status} {state}: {title}")
            else:
                print(f"[{index}/{len(pins)}] {status} id={detail.get('id', '?')}: {title}")
        else:
            failures += 1
            print(f"[{index}/{len(pins)}] {status} FAILED: {title} :: {body}")
        results.append({"index": index, "title": title, "status": status, "body": body})
        if status in (401, 403):
            print("Authentication failed; stopping. Create a fresh token.", file=sys.stderr)
            break
        if args.delay > 0 and index < len(pins):
            time.sleep(args.delay)

    if args.report:
        with open(args.report, "w", encoding="utf-8") as handle:
            json.dump({
                "api": api,
                "dry_run": bool(args.dry_run),
                "count": len(pins),
                "failures": failures,
                "results": results,
            }, handle, indent=2)
        print(f"Report: {args.report}")
    print(f"Done: {len(pins)} sent, {failures} failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
