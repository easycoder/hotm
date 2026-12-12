# Change

**Reload the site.** The Account dialog now creates, copies, lists and revokes API tokens. The write API itself is already live; restart the API only if it predates this change.

- Tokens: `POST /auth/tokens` (signed in, origin-gated), `GET /auth/tokens`, `POST /auth/tokens/{id}/revoke`. The token is shown once, stored as a hash, and carries only `pins:write`; no admin token exists.
- Creates: `POST /v1/pins` takes one `PinCreate` body with `Authorization: Bearer …`, sets the owner from the token, and returns `201` plus `Location`. A same-place create uses a 1 m guard: identical details from the owner returns `200` with the existing pin; different details returns `409` with `existing_pin_id`; another owner's public pin returns a generic `409`. Another owner's private or suspended pin is invisible and recorded for the admin queue.
- Preview: `POST /v1/pins/preview` validates and reports the same verdict without writing a pin, conflict row or audit row. The runner uses it for test mode.
- Tooling: `tools/create_api_token.py` logs in and creates a token; `tools/import_pins.py` reads a JSON list, runs `--dry-run` through the preview endpoint, then the real create, retries `429`, and writes a report. The full workflow is in `docs/import-pins.md`.
- Conflicts are at `GET /admin/pin-conflicts`; creates write to `api_audit`. The in-process write limit is 120 per minute per token.
- The Reference now covers personal tokens, the preview route, the `/v1/pins` body, same-place behaviour and the test-then-real import recipe. The Account dialog now has an **API tokens** section for creating, copying, listing and revoking tokens. The name field has a visible **Token name** label, and the one-time secret box is hidden unless the API actually returns a token. The section explains that the list shows only the name and prefix. 82 API tests pass; unknown pin fields are rejected with 422.
