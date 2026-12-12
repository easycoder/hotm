# Change

**Restart the API.** This adds the first machine-to-machine write: `POST /v1/pins` with a personal access token.

- Tokens are created while signed in with `POST /auth/tokens`, listed at `GET /auth/tokens`, and revoked with `POST /auth/tokens/{id}/revoke`. They are shown once, stored as hashes, and carry only `pins:write`. No admin token exists.
- `POST /v1/pins` takes the normal pin fields with `Authorization: Bearer …`, sets the owner from the token, and returns `201` with the pin id. It never accepts a session cookie.
- A create within `HOTM_PIN_COLLISION_M` (default 1 m) of an existing pin: identical details from the same owner returns the existing pin with `200`; different details returns `409` with `existing_pin_id`; another owner's public pin returns a generic `409` with no other-owner details. Another owner's private or suspended pin is invisible and is recorded for the admin queue instead.
- Conflicts appear at `GET /admin/pin-conflicts`; every machine create is written to `api_audit`. The in-process write limit is 120 per minute per token.
- 79 API tests pass. Token management is API-only for now; the account-dialog UI is the next piece.
