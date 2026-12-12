# Here On The Map

A mobile-first map of places and the stories people write about them. Put a pin
on a building, a street or a country; the zoom at which you placed it decides
how close you have to be for it to appear.

This is a rebuild of the 2019 prototype, moved to the current AllSpeak runtime.
The old site was a WordPress plugin demonstration; the archive of it is in
`various/` and the recovered source and content are the seed for this one.

## Layout

| Path | What it is |
|---|---|
| `ui/` | The AllSpeak browser page: Leaflet map, pin scan, story panel |
| `ui/manual.html` | The user guide (the **User guide** tab) |
| `ui/reference.html` | The organisation and API reference (the **Reference & API** tab) |
| `ui/search.html` | The desktop search lab for the public API |
| `ui/js/osm.js` | The `osm` map plugin, modelled on the bundled `gmap` vocabulary |
| `api/` | FastAPI service over SQLite, seeded from the archive |
| `api/seed/` | 72 public legacy pins, 3 authors, 39 tags, 32 photographs |
| `public_api_demo.py` | Interactive client for the public read API |
| `deploy/` | Caddy, systemd and the two deploy scripts |
| `PLAN.md` | What the archive contains, the architecture and the milestones |
| `DIFF.md` | What changed most recently |

## Live

- UI: <https://hotm.eclecity.net>
- API health: <https://hotm-api.eclecity.net/health>
- Public API: <https://hotm-api.eclecity.net/public/pins?min_zoom=3&max_zoom=10&tags=country&limit=5>

## Quick start

Two terminals:

```bash
# Terminal 1 — the API
cd api
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload --port 8000

# Terminal 2 — the UI
cd ui
python3 -m http.server 8080
```

Open <http://localhost:8080>. The map starts over Europe, where the archive's
content is. Click a yellow pin to read its story. The user guide is at
<http://localhost:8080/manual.html> and the API reference at
<http://localhost:8080/reference.html>; both open from **Help & reference**
under the map.

The UI fetches its API address from `ui/config.json`; it is `localhost:8000`
in the checkout. Production uses `ui/config.production.json`, copied into place
by `deploy/deploy-ui.sh`.

The public search lab is at <http://localhost:8080/search.html>; it keeps the
last search in the browser, can copy the API URL or a curl command, and its
**Use my location** and **Paste location** buttons preload a nearby search.

The machine-to-machine write API is `POST /v1/pins` with a personal access
token (`pins:write`). Tokens are created from the signed-in account with
`POST /auth/tokens`; the full token, preview and batch-run workflow is in
[`docs/import-pins.md`](docs/import-pins.md).

With the API running, the unauthenticated public read API is at
<http://localhost:8000/public/pins> and <http://localhost:8000/public/pins/{id}>.
The reference is in <http://localhost:8000/docs>. To ask it questions from the
terminal:

```bash
python3 public_api_demo.py
```

## Deployment

See [deploy/README.md](deploy/README.md). The short version: the UI is static on
a DreamHost subdomain and the service runs on Hetzner behind Caddy, with both
under `eclecity.net` so the session cookie stays first-party.

## Status

Map, pins, stories, accounts, email verification, password reset, and
all 194 UN member country pins are live. An unauthenticated public API searches
pins by zoom band, tag (including negations), named area, place, date and more,
and returns one pin's full text; see
[api/README.md](api/README.md#endpoints). The **Help & reference** button opens
the user guide and an organisation/API reference at
[ui/reference.html](ui/reference.html).
Create/edit/delete for your own pins are live. Sign in, click the map to add a
pin, then build its story from rows: headings, Markdown text and photographs
that run full width, sit beside their text, or are centred. Opening a pin puts
the story on the whole panel, with Close, Edit and Delete fixed at the bottom;
the map returns when you close it. Uploaded images are resized and stripped of
metadata in the browser before they are uploaded. Uploads are capped at 50
photographs and 20 MB per account, shown in the Account dialog. An image row
can also point at a direct `http(s)` URL, which uses no account storage and
does not count towards the 50. The API never accepts an upload: API-created
pins use image URLs only. The 20 most-used tags in the
current view are offered as tappable chips. Keep a pin private if you prefer.
**Message admin** under the map opens a contact panel; a signed-in message is
also stored as a normal thread for the admin, so they can reply in the app.
Someone else's pin has **Message** and **Report** buttons. Signed-in readers
get a **Messages** count and a conversation reader with **Show all**, **Reply**
and small timestamps. A report emails the admin and opens in an admin-only
**Reports** viewer with a date range; the admin can suspend the pin pending
investigation, uphold and suspend it, or dismiss the complaint. Suspension is a
separate flag from *private*, so the owner cannot undo it; the owner still sees
the pin with an orange marker and a warning, and may delete it; deleting closes
open reports and tells their reporters. Administrators see every pin, including
private and suspended ones, and can edit, move or delete any of them. Every account has a
unique username; existing archive users are given one from their name.
**Account** opens a dialog for changing the display name, username, password or
email, and shows image-storage use; a new email is confirmed by a link before
it takes effect.

The UI is an installable PWA: add it to a phone's home screen and the shell
opens offline. Pins, photographs and map tiles still need the network.

Empty pins are removed lazily: when pins are next read, any pin older than 30
days with no story is deleted. The 2019 archive's empty placeholders were
cleared this way, leaving the pins that carry a story. The opening splash uses
an AI-generated scene in place of the archive's potentially copyrighted
artwork.

Pin selection follows the zoom: pins at a lower zoom are ignored, so a country
disappears when you zoom in. Pins are filled from the current level upward,
with a stable random sample at crowded levels; a **More pins** button appears
when some were left out. The cap defaults to 40 and is configurable.

The draggable divider, tag discovery beyond the top 20 and live updates are the
next milestones in [PLAN.md](PLAN.md).
