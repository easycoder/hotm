# Importing pins through the write API

This is the machine-to-machine path for a registered account, including an
organisation that generates a list of places. It is one request per pin; there
is no batch endpoint and no external id. The numeric pin id returned by a real
create is the identifier to keep.

The API is live at `https://hotm-api.eclecity.net`. The interactive schema is
at `https://hotm-api.eclecity.net/docs`, and the raw contract is
`https://hotm-api.eclecity.net/openapi.json`.

## 1. Create a token

The token belongs to one account, is shown once, and carries only the
`pins:write` scope. It never grants admin access. The site's Account dialog has
an **API tokens** section for creating, copying and revoking tokens; the CLI
below is the equivalent for a terminal.

```bash
python3 tools/create_api_token.py \
  --email you@example.com \
  --name "Mountain peaks import"
```

Enter the account password at the prompt. The script logs in through the normal
session route and calls `POST /auth/tokens`; the password is not stored. Copy
the printed token into the environment, not into a file that will be committed:

```bash
export HOTM_API_TOKEN='hotm_...'
```

Tokens can also be created directly with `POST /auth/tokens` while signed in.
They can be listed at `GET /auth/tokens` and revoked at
`POST /auth/tokens/{id}/revoke`.

The account must be email-verified. A token is a random value in the form
`hotm_<prefix>_<secret>`; only its SHA-256 hash is stored, so it cannot be
recovered later. It has a name (`"Mountain peaks import"`), an expiry
(1–365 days, default 365), a `last_used_at` timestamp and the fixed
`pins:write` scope. An account may hold up to 20 active tokens; revoke an old
one before making another. If a token is lost, revoke it and create a new one.

## 2. Write the list

The input is a JSON array, or an object with a `pins` array. Each item uses the
normal pin fields:

```json
[
  {
    "title": "Mont Blanc",
    "latitude": 45.8326,
    "longitude": 6.8652,
    "zoom": 8,
    "lang": "en",
    "tags": ["mountain", "peak", "france"],
    "story": "The highest peak in the Alps, on the French-Italian border."
  },
  {
    "title": "Mount Everest",
    "latitude": 27.9881,
    "longitude": 86.9250,
    "zoom": 8,
    "lang": "en",
    "tags": ["mountain", "peak", "nepal"],
    "story": "The highest point on Earth, in the Himalayas."
  }
]
```

The fields are:

| Field | Required | Meaning |
| --- | --- | --- |
| `title` | yes | 1–200 characters after trimming. |
| `latitude` | yes | Number from −90 to 90. |
| `longitude` | yes | Number from −180 to 180. |
| `zoom` | yes | Integer 0–22: the map level at which the pin appears. |
| `tags` | yes | Array of 1–5 strings, each up to 40 characters. Lower-cased and de-duplicated; a comma-separated string is also accepted. |
| `story` | no | Markdown text, kept under 50,000 characters. An empty pin is removed after `HOTM_EMPTY_PIN_DAYS` (30 by default); include a story for a real import. |
| `story_format` | no | `markdown` (default) or `html`. HTML is converted to Markdown blocks; prefer Markdown. |
| `rows` | no | Typed story blocks, described below. If present, this replaces `story`. |
| `private` | no | Boolean, default `false`. Only the owner sees a private pin. |
| `lang` | no | BCP 47 language tag, default `en`. |

Unknown fields are rejected with `422`; in particular there is no `id`,
`user_id`, `owner`, `created_at` or `suspended` field. The token owner is
always the pin owner.

## Typed story rows

Most imports should use `story` as one Markdown string. Use `rows` when the
content needs headings or image layouts:

```json
"rows": [
  {"format": "heading2", "text": "The summit"},
  {"format": "text", "markdown": "The highest point in the range."},
  {"format": "image", "src": "https://example.com/summit.jpg",
   "alt": "The summit ridge", "layout": "full", "width": 100}
]
```

- `text` uses `markdown`.
- `heading1`, `heading2`, `heading3` use `text`.
- `image` uses `src`, `alt`, `layout` (`full`, `left`, `right` or `center`),
  optional `width` (10–100), and optional `markdown` for a side caption.
- A story may have at most 60 rows. Image `src` must start with `/media/`,
  `http://` or `https://`; `alt` is at most 500 characters.
- Legacy `fact`, `list` and `link` rows are accepted, but do not use them for a
  new import.

Coordinates are checked to be within ±90 / ±180, and zoom to 0–22.

## 3. Test first

`POST /v1/pins/preview` validates the same body and runs the same-place check
without writing a pin, a conflict row or an audit row.

```bash
python3 tools/import_pins.py peaks.json \
  --dry-run \
  --report peaks-preview.json
```

A valid new pin returns `200` with `{"dry_run": true, "valid": true,
"duplicate": false, "pin": {...}}`, where `pin` echoes the normalised request
body. An identical existing pin from the same owner returns `duplicate: true`
and its `existing_pin_id`. A collision with different details returns `409`
with `existing_pin_id` when the existing pin is yours, or a generic message
when it belongs to someone else. A `422` is a field validation error, including
an unknown field. Nothing is written in preview mode, so it is safe to run
repeatedly.

Review `peaks-preview.json`. Resolve every `409`/`422` before the real run.

## 4. Run for real

```bash
python3 tools/import_pins.py peaks.json \
  --report peaks-created.json
```

A create returns `201` with the pin detail and a `Location: /v1/pins/{id}`
header. Keep the report: it contains the numeric pin ids. A repeated identical
create from the same owner returns the existing pin with `200`; a same-place
pin with different details returns `409`. The check is a one-metre radius and
runs inside the insert transaction, so two concurrent identical requests cannot
both create a pin.

## Status codes and what to do

| Status | Meaning | Runner behaviour |
| --- | --- | --- |
| `200` | Preview valid, or identical existing pin | Recorded; duplicate is a warning |
| `201` | Pin created | Recorded with id |
| `401` | Missing, expired or revoked token | Stop and make a new token |
| `403` | Account unverified or missing `pins:write` | Stop and verify the account |
| `409` | Same place, different details, or another owner's public pin | Recorded; raise for review |
| `422` | Invalid field or body | Recorded; fix the item |
| `429` | More than 120 creates per minute for this token | Retried with `Retry-After` |

The runner is sequential and sleeps `0.6` seconds between requests by default;
use `--delay` if the account has a reason to go slower. It does not retry a
`409` or `422`, because those need a human decision.

## Duplicate and private-pin rules

- Same owner, within one metre, identical canonical details: the existing pin
  is returned; no second record.
- Same owner, within one metre, different details: `409`, with
  `existing_pin_id`; no second record.
- Another owner's public pin within one metre: generic `409`; the runner sees
  no title, story or tags. The attempt is queued at
  `GET /admin/pin-conflicts` (admin session only).
- Another owner's private or suspended pin: invisible to the caller. The pin is
  created and a silent admin conflict is recorded. Do not try to infer whether
  a private pin exists from the response.

## What not to do

- Do not put the token in a query string, a URL, a commit, or a public gist.
- Do not use the browser session cookie against `/v1`; it deliberately ignores
  it.
- Do not expect a batch endpoint. One request per pin keeps failures and
  retries isolated.
- Do not rely on title or coordinates as a durable id for later edits. Keep the
  numeric pin id from the create response.
