#!/usr/bin/env python3
"""Create a personal access token for the Here On The Map write API.

The password is entered at a prompt so it does not land in shell history. The
token is printed once; copy it into the environment of the import tool and do
not commit it.
"""
from __future__ import annotations

import argparse
import getpass
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request


def request(opener, method: str, url: str, payload: dict | None = None) -> tuple[int, dict | str]:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=20) as response:
            body = response.read().decode("utf-8")
            try:
                return response.status, json.loads(body)
            except json.JSONDecodeError:
                return response.status, body
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8")
        try:
            return error.code, json.loads(body)
        except json.JSONDecodeError:
            return error.code, body


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default=os.environ.get("HOTM_API_URL", "https://hotm-api.eclecity.net"))
    parser.add_argument("--email", required=True, help="the account email")
    parser.add_argument("--name", default="Import tool", help="a name for this token")
    parser.add_argument("--days", type=int, default=365, help="lifetime in days (1-365)")
    args = parser.parse_args()

    api = args.api.rstrip("/")
    password = os.environ.get("HOTM_PASSWORD") or getpass.getpass("Password: ")
    if not password:
        print("A password is required.", file=sys.stderr)
        return 2

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    status, body = request(
        opener, "POST", f"{api}/auth/login",
        {"email": args.email, "password": password},
    )
    if status != 200:
        print(f"Login failed ({status}): {body}", file=sys.stderr)
        return 1

    status, body = request(
        opener, "POST", f"{api}/auth/tokens",
        {"name": args.name, "expires_in_days": args.days},
    )
    if status != 201 or not isinstance(body, dict) or "token" not in body:
        print(f"Token creation failed ({status}): {body}", file=sys.stderr)
        return 1

    print("Token created. It is shown once; store it securely:")
    print(body["token"])
    print(f"Name: {body['name']}  Prefix: {body['prefix']}  Scopes: {', '.join(body['scopes'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
