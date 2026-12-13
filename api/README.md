# Here On The Map API

FastAPI service over SQLite, seeded from the 2019 archive. The live service is
at `https://hotm-api.eclecity.net`.

## Run it locally

```bash
cd api
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

The first start creates `api/hotm.db` and imports `api/seed/legacy.json`:
72 public pins, 3 author accounts (attribution only, no passwords), 39 tags.
If `api/seed/legacy-private.json` is present, the archive's one private pin is
imported once as well; it is gitignored and does not travel with the public
repo. To rebuild, stop the service, delete `api/hotm.db`, and start it again.

Registration and password-reset emails are appended to `api/mail.log` when no
mail transport is configured, so a local run can copy the link. The live
service uses the DreamHost relay described in `deploy/README.md`, or SMTP if
those settings are provided.

Open <http://localhost:8000/docs> for the API reference.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `HOTM_DB` | `api/hotm.db` | SQLite file |
| `HOTM_MEDIA_DIR` | `api/seed/media` | Directory served at `/media` |
| `HOTM_SEED` | `api/seed/legacy.json` | Public archive import |
| `HOTM_PRIVATE_SEED` | `api/seed/legacy-private.json` | Local-only private pin import |
| `HOTM_PUBLIC_API_URL` | `http://localhost:8000` | Browser-facing base for `/media` links |
| `HOTM_FREE_IMAGE_BYTES` | `20971520` | Site-editor upload allowance per account (20 MB) |
| `HOTM_UPLOAD_PHOTO_LIMIT` | `50` | Site-editor uploads per account; `0` removes the count cap |
| `HOTM_UI_ORIGIN` | localhost origins | Allowed CORS origins, comma-separated |
| `HOTM_UI_URL` | `https://hotm.eclecity.net` | Base of verification and reset links |
| `HOTM_SECRET` | development placeholder | Session signing secret |
| `HOTM_HTTPS_ONLY` | `0` | Set to `1` in production |
| `HOTM_MAIL_URL` | empty | Optional mail relay endpoint |
| `HOTM_MAIL_SECRET` | empty | Shared secret for the relay |
| `HOTM_MAIL_FROM` | `no-reply@hotm.eclecity.net` | Envelope sender |
| `HOTM_MAIL_LOG` | `api/mail.log` | Where a local/fallback mail is recorded |
| `HOTM_SMTP_HOST` … | empty | SMTP alternative; see `config.py` |
| `HOTM_PIN_LIMIT` | `40` | Default page size (maximum 100) |
| `HOTM_ZOOM_WINDOW` | `0` | Levels below the current zoom that still count; `0` means a lower-zoom pin disappears as you zoom in |
| `HOTM_EMPTY_PIN_DAYS` | `30` | Delete an empty (no-story) pin once it is this old; `0` disables |

## Story rows

A pin's `story` is stored as a small JSON envelope of typed rows:

```json
{"version": 3, "rows": [
  {"format": "heading1", "text": "A day in Leeds"},
  {"format": "text", "markdown": "First **paragraph**."},
  {"format": "image", "layout": "left", "src": "/media/uploads/2026/12/abc.jpg",
   "alt": "The town hall", "width": 40, "markdown": "Text beside the picture."}
]}
```

The editor has eight row styles, all selected with `format`:

- `heading1`, `heading2`, `heading3` — a heading in `text`
- `text` — Markdown in `markdown`
- `image` — a photograph with `layout` (`full`, `left`, `right` or `center`),
  `src`, `alt`, an optional `width` percentage, and, for the left and right
  layouts, the Markdown that sits beside it in `markdown`

A `left` or `right` image has its picture on that side and its text on the
other. A `center` image is as wide as its `width`; a `full` image is always the
full width of the story column. Links in Markdown are ordinary links, and
`[the mill](pin:42)` opens another pin on the same page.

The 2019 archive stored CKEditor HTML; it is converted at seed time and by an
idempotent migration on startup. Version 3 splits each old text row at blank
lines, turns headings into heading rows and lifts standalone images out as
image rows. Version 2's `fact`, `list` and `link` rows and version 1's flat
`sections` are still read and are converted on the next save.

`GET /pins/{id}` returns three views of the same content: `story` is the rows
joined as one Markdown document, `story_html` is that rendered and sanitised,
and `rows` is the structured list the editor loads. `POST` and `PATCH` accept
`rows` directly; they still accept plain Markdown in `story` and split it into
rows.

## Photographs: site uploads only

The API is URL-only. `POST /media` is not part of it: the route is hidden from
OpenAPI and rejects a request that does not come from `HOTM_UI_ORIGIN`, so a
script following the API documentation cannot upload. An API client must put
an absolute `http://` or `https://` URL in an image row's `src`; the bytes stay
on the client's own host.

For the site's own editor, `POST /media` takes a signed-in multipart upload
(`file`, optional `width` and `height`) and returns `{id, url, width, height}`.
The browser resizes to 1600 pixels and re-encodes first, so EXIF and GPS do not
travel. The route checks the bytes are JPEG, PNG or WebP, caps the file at
12 MB, writes it under `HOTM_MEDIA_DIR/uploads/YYYY/MM/`, and serves it from
`/media`. Each account may add `HOTM_UPLOAD_PHOTO_LIMIT` files (50 by default)
within `HOTM_FREE_IMAGE_BYTES` (20 MB by default); reaching either limit
returns 413. The Account dialog shows both counts. Uploaded files keep
counting after a pin is deleted; only image links avoid the cap.

## Country pins

`seed/countries.json` holds the country pins: title with flag, facts and a list
of first-level subdivisions. Each pin has a plain `source` text and a `sources`
list naming mledoze/countries (ODbL), the World Bank population series
(CC BY 4.0), dr5hn's subdivisions (ODbL) and Wikipedia (CC BY-SA 4.0), with
that country's article URL. The browser shows the links as a "Sources:" line
under the title; the story no longer carries a separate sources row.
`seed/countries-todo.md` tracks which UN members have one.

Rebuild a batch, then import it (the target database must already have a user
with `users.is_admin = 1`):

```bash
cd api
.venv/bin/python tools/build_countries.py --codes FR,DE,IT
.venv/bin/python tools/import_countries.py
```

`build_countries.py --all` generates every UN member; it fetches open data
(mledoze countries, World Bank population, dr5hn subdivisions) so the server
never needs network access for this. The committed seed now carries all 194 UN
members, and `import_countries.py` added the 176 that were missing to the 18
already present. The import is idempotent: a country whose title already exists
is brought up to date with its `source` and `sources` rather than inserted
again. On startup, a one-off `country_sources_v3` migration removes the earlier
Sources row and puts the per-country text and links on the pin.

## Tags

Every pin carries one to five tags; `POST /pins` and the update routes reject a
pin with none or with more than five. Tags are lower-cased and trimmed, and a
tag is at most 40 characters.

`GET /pins?tags=a,b` returns the pins carrying **any** of the listed tags. The
UI's filter bar shows the 20 most-used tags in the current viewport (`GET
/tags` with the same bounds and zoom), wrapping onto more lines on a phone,
keeps the selection in browser storage under `hotm.tags`, and sends it with
each scan. The editor offers the global 20 as tappable chips, while its text
field still accepts a new tag.

Country pins are tagged `country`, by the importer and by the startup backfill.
A pin with no tags gets `story`; the archive's ordinary pins were given a
one-off `street` tag so the first filter could find them. Two archive pins
already held five tags, so their last tag was dropped to stay within the cap
(the original tags remain in `seed/legacy.json`).

## Languages

`pins.lang` records the language the owner wrote in (BCP 47). `POST /pins`
accepts `lang` and defaults to `en`; the browser sends the language chosen in
the banner.

`users.lang` records the reader's own language, for messages and future
features. It defaults to `en`, is set from the chosen language at registration,
and can be changed while signed in with `POST /auth/lang`. It is returned by
`/auth/me` and by login. Existing accounts were migrated as `en`.

When the page opens signed in, the account's language wins over the browser's
stored choice: the interface stores it and reloads once if they differ. The
same happens after a login, so the language follows the account rather than
the device. A signed-out visitor keeps the browser's choice.

The UI's own strings live in `ui/strings.json`, one entry per key for each
offered language (en, fr, de, it, es, pt); adding a language is a matter of
adding a block there and an option in the layout.

This first step localises the interface and records the pin's language. It does
not translate pin content: titles and stories remain as the owner wrote them,
and the country pins' fact labels are still English data. Per-pin translations
are the next layer (a `pin_translations` table keyed by `pin_id` and language).

## Traffic and budgets

Every request is counted per day, route group and status in the `traffic`
table — no addresses, no user agents, nothing that needs consent. An admin can
read the totals at `GET /admin/usage` (today's routes, the month, a 30-day
series, and translation use), or run `tools/traffic_report.py` on the server.

Translation is metered in `usage`. When the translation path is added it must
call `usage.record_translation(characters)`; the counter is compared with
`HOTM_TRANSLATE_FREE_CHARS` (default 500,000) and the admin is emailed once at
50%, 80% and 100% of the allowance. `HOTM_ADMIN_ALERT_EMAIL` overrides the
recipient; otherwise the first user with `is_admin = 1` is used.

## Endpoints

**Public API**

The two routes below are the stable, unauthenticated read surface for third
parties. They ignore the session, never return a private or suspended pin, and
answer any browser origin; the response echoes the caller's origin and allows credentials, because the browser runtime's `rest get` sends them. The public routes never read the session.
They also appear in `/docs`. The interactive client at
`../public_api_demo.py` asks for the parameters and prints the results. The
organisation-facing version, with the place model and bulk-import guidance, is
`../ui/reference.html`.

- `GET /public/pins` — `{pins: [{id, title, distance_m?}], total, offset,
  limit}`. `min_zoom` is inclusive and `max_zoom` exclusive, matching "at and
  above one level and below another"; the default band is every stored level,
  including the five legacy pins at level 20. New pins are capped at 19. `tags`
  is comma-separated: positive names match **any** one, a name prefixed with
  `-` excludes pins carrying it, and any number of negations can be combined
  (`store,-country,-museum`). Any other query parameter is a named-area
  filter, `country=Italy` or `state=Tuscany`: a pin matches `country:italy`,
  `italy`, `country=italy`, both `country` and `italy`, or is the entity pin
  tagged `country` and titled Italy (up to 5 area filters, one per level).
  `north`/`south`/`east`/`west` limit a rectangle
  (all four or none); `near_lat`/`near_lng` with `radius_m` or `radius_km`
  search around a point, return `distance_m`, and sort nearest first by default.
  `created_after`/`created_before` and `updated_after`/`updated_before` take ISO
  8601 times (lower inclusive, upper exclusive); `lang` and `has_story` filter
  the rest. `sort` is a comma-separated list of `zoom`, `title`, `created`,
  `updated` and `distance`, each optionally prefixed with `-` for descending;
  with no sort, a centre means distance and otherwise zoom,title. `limit`
  (1–1000, default all up to 1000) and `offset` page the result; `total` is the
  count before them and `offset`/`limit` are echoed.
- `GET /public/pins/{id}` — `{id, title, author, lang, zoom, latitude,
  longitude, source, sources, tags, created_at, updated_at, story, rows}`.
  `source` is a plain-text attribution and `sources` is a list of
  `{name, url}` links; both are empty for an ordinary owner-written pin.
  `story` is the full
  text as one Markdown document; `rows` is the same content as typed blocks,
  with image rows carrying `src`, `alt`, `layout` and `width`. Private and
  suspended pins answer 404, so the API cannot be used to confirm they exist.

```bash
curl 'https://hotm-api.eclecity.net/public/pins?min_zoom=3&max_zoom=10&tags=country&limit=5'
curl 'https://hotm-api.eclecity.net/public/pins?near_lat=53.7973&near_lng=-1.5497&radius_km=2&tags=leeds,-country'
curl 'https://hotm-api.eclecity.net/public/pins?country=Italy&has_story=true'
curl 'https://hotm-api.eclecity.net/public/pins?country=United%20Kingdom&county=West%20Yorkshire'
curl 'https://hotm-api.eclecity.net/public/pins/42'
```

**Pins**

- `GET /pins?north=&south=&east=&west=&zoom=&limit=&seed=` — a page of pins:
  `{pins, has_more, total, limit, seed}`. Pins at a lower zoom than `zoom` are
  ignored. Candidates are filled from `zoom` upward; at each level a
  deterministic hash of `seed` and the pin id chooses the sample, so the same
  seed gives the same pins while panning. A new seed reshuffles. `has_more` is
  true when pins were omitted.
- `GET /pins/{id}` — one pin with joined `story`, safe `story_html`, and `rows`.
- `GET /tags?north=&south=&east=&west=&zoom=&limit=` — tag counts. With the
  viewport, counts cover the candidate pins the map could show (plus the
  reader's own private pins) before the 40-pin sample; without it, the list is
  the global popularity list used by the editor.
- Any read of pins or tags first removes empty pins older than
  `HOTM_EMPTY_PIN_DAYS`; the age is measured from `created_at`. A pin that has
  gained a story is no longer a candidate. This is a lazy sweep, not a cron job.
- `POST /pins` — create (signed in).
- `PATCH /pins/{id}`, `POST /pins/{id}/update` — edit (owner).
- `DELETE /pins/{id}`, `POST /pins/{id}/delete` — delete (owner).
- `GET /media/...` — photographs.
- `POST /media` — the site editor's private upload route; not part of the API
  (hidden from OpenAPI, origin-gated, and capped).

**Write API for registered users**

This is a machine-to-machine surface, separate from the public read API and
from the browser session. The only credential is a personal access token with
the `pins:write` scope. Tokens are created while signed in, shown once, stored
only as a hash, and can be revoked. There is no admin scope and no cookie
fallback on `/v1`; a non-admin token may update only pins owned by its account,
while an admin token keeps the admin's cross-owner override.

- `POST /auth/tokens` — create a token for the signed-in account. Body
  `{"name": "Import tool"}` and optional `expires_in_days` (1–365, default 365).
  The response contains the token once; later reads never return it. The route
  is origin-gated against the approved UI origins.
- `GET /auth/tokens` — list the signed-in account's active tokens (name,
  prefix, scopes, expiry). Revoked and expired rows are retained for audit but
  hidden by default; add `?include_revoked=true` to include them. Secrets are
  never returned.
- `POST /auth/tokens/{id}/revoke` — revoke one token immediately.
- `POST /v1/pins/preview` — validate a create and run the same-owner check
  without writing. Returns a `PinPreview` with `dry_run`, `duplicate`,
  `near_duplicate`, `existing_pin_id`, `existing_title` and `distance_m`; a
  different-content near duplicate returns `409`. No audit or conflict row is
  written.
- `POST /v1/pins` — create one pin with `Authorization: Bearer hotm_...`.
  Body is the normal `PinCreate` shape: `title`, `latitude`, `longitude`,
  `zoom`, `source`, `sources`, `story` or `rows`, `tags` (at least one), `lang`,
  optional `private`, optional `allow_near_duplicate`. The token owner is the pin
  owner. A pin created through this route carries `origin: "api"`; a pin created
  through the site carries `origin: "ui"`. The field is read-only and is not accepted in the create body; its text values leave room for future origins. There is no `user_id`,
  batch or external id; the returned numeric pin id is the only identifier.
- `PATCH /v1/pins/{id}` — update one pin. Body is the normal `PinUpdate` shape
  and only the fields sent change. `pins:write` covers it. A non-admin token may
  update only its own account's pins (another answers `403`); an admin token
  may update any pin.
- A create within `HOTM_PIN_COLLISION_M` (default 5 metres) of **the same
  owner's** pin: identical details returns the existing pin with `200`;
  different details returns `409` with `existing_pin_id`, `existing_title` and
  `distance_m`. Different owners at the same place are always allowed, so a
  new pin can deliberately share a location. `allow_near_duplicate: true`
  forces the same owner's new pin through without the prompt.
- `pin_conflicts` is retained for legacy and manually inserted review rows; a
  create no longer writes one. The review queue is
  `GET /admin/pin-conflicts?status=open` (admin session only).
- Each create is written to `api_audit`. The in-process limit is
  `HOTM_API_WRITE_PER_MINUTE` (default 120 per token); a multi-worker
  deployment needs a shared limiter.

The full import workflow, including the token helper, the JSON list format and
the dry-run runner, is in [`../docs/import-pins.md`](../docs/import-pins.md).

```bash
TOKEN=$(curl -s -X POST https://hotm-api.eclecity.net/auth/tokens \
  -H 'Content-Type: application/json' -b cookies.txt \
  -d '{"name":"Import tool"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')

curl -X POST https://hotm-api.eclecity.net/v1/pins \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"title":"New place","latitude":53.8,"longitude":-1.55,"zoom":12,"story":"A story.","tags":["leeds"]}'
```

**Accounts**

- `POST /auth/register` — create, or claim a legacy author with the same email.
  Requires `email`, `name`, a unique `username` (3–24 letters, numbers, `_`
  or `-`, stored lowercase) and a password. Existing archive users are
  backfilled with a slug of their name when the service starts.
- `POST /auth/verify` — consume a verification token and sign that browser in, unless it already has a session.
- `POST /auth/resend` — send another verification link.
- `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`.
- `GET /auth/usage` — uploaded-image bytes, the account allowance, upload
  count and 50-photo cap for the Account dialog; remote image links are not
  counted.
- `POST /auth/lang` — the signed-in reader's language (`{"lang": "fr"}`).
- `POST /auth/name` — change the display name shown on pins.
- `POST /auth/username` — change the signed-in account's username.
- `POST /auth/password` — change the password; the current password is
  required.
- `POST /auth/email` — ask to change the email address; the current password
  is required and a confirmation link goes to the new address.
- `POST /auth/email/confirm` — consume that link and move the account; the old
  address is then sent a notice.
- `POST /auth/forgot`, `POST /auth/reset` — one-hour reset links.

**Messages**

- `POST /messages` — without `pin_id`, the public contact form
  `{"message": "..."}`. A signed-in note is stored as a normal thread for the
  first admin user and emailed to `HOTM_ADMIN_ALERT_EMAIL`/the admin, so the
  admin can answer it in **Messages**. An anonymous note is email-only (there
  is no account to reply to) and remains in `/admin/messages`. With `pin_id`,
  the sender must be signed in, the pin must be public and not their own, and
  the message is stored for that pin's owner with `to_user_id`; it is never
  emailed. User messages keep only the sender's display name.
- `GET /messages` — the signed-in reader's inbox as conversations, newest
  first: `{threads, unread}`. Each thread carries the other display name, pin
  title, latest preview, the newest four messages, `total`, `has_more` and its
  unread count. Each message carries `timestamp` (Unix milliseconds), so the
  UI can show local time; bodies are escaped and no username or email is
  exposed.
- `GET /messages/threads/{id}` — the full conversation, for **Show all**.
- `POST /messages/threads/{id}/read` — mark that conversation read.
- `POST /messages/threads/{id}/reply` — reply to the other participant in the
  conversation; it stays in the same thread and is not emailed.
- `POST /messages/{id}/reply` — the older single-message reply route; it joins
  the message's thread.
- `POST /messages/read` — mark all of the signed-in reader's messages read.
- `GET /admin/messages` — the last 50 anonymous contact-form messages only
  (admin only).

## Reports

- `POST /reports` — a signed-in complaint `{"pin_id": 42, "reason": "..."}`
  about a public pin the reporter does not own. It stores a report, emails the
  admin, and appears in the admin Reports viewer. Duplicate open/pending
  reports by the same reader are refused.
- `GET /reports?start=YYYY-MM-DD&end=YYYY-MM-DD` — admin only, newest first,
  up to 100. Omit the dates for the latest reports. Each row carries the pin
  title, reporter/owner display names, escaped reason, status and current pin
  state.
- `POST /reports/{id}/action` — admin only, `{"action": "pending"}`,
  `"upheld"` or `"dismiss"`. `pending` suspends the pin for investigation,
  `upheld` suspends it as a confirmed complaint, and `dismiss` restores it.
  The reporter always gets a normal internal message; the owner gets one when
  the pin is suspended and when a dismissal makes it visible again.

A report suspends the pin through a separate `suspended` column, not
`private`: the owner cannot undo it by changing the pin's privacy; editing or moving is refused while suspended, though the owner may delete it. Administrators see suspended and private pins in map/pin/tag reads, receive `can_edit: true`, and may edit, move or delete any pin. Deleting closes any open or pending reports, marks them dismissed and sends each reporter a standard internal message. Suspended
pins are omitted from public map, pin and tag reads; their owner still
receives them with `suspended: true` so the viewer can show an orange marker
and warning.

The browser runtime's `rest` vocabulary is GET and POST only, so update and
delete have POST aliases beside the PATCH and DELETE routes. The UI uses the
POST forms.

## Tests

```bash
cd api
PYTHONPATH=. .venv/bin/pytest -q
```

The tests use a temporary database and mail log, and point the private seed at
a nonexistent file, so they depend only on the public archive.
