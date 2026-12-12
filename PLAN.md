# Here On The Map — how to resume

_Examined 2026-12-09. Sources: the two logs in `various/` and the 2019-03-03 WordPress archive._

## What the archive actually contains

It is not just a layout reference. It is the complete, working 2019 site:

- **The application source.** `wp-content/plugins/easycoder/` holds the EasyCoder 2.2.0 runtime and its plugins. The `ec_scripts` table holds `users`, `stories` and `fileman`; the main `hereonthemap` script was loaded from GitHub and is reproduced, block by block, in the "Tech: Home Page" post.
- **The content.** `ec_markers` has 73 pins (16 with stories), `ec_users` has 3 accounts, `ec_tags` has 51 tags. `resources/2019/…` holds 34 uploaded photographs (9.4 MB) whose URLs the old stories still point at.
- **The data model and API.** `easycoder/rest-local.php` shows the PHP/MySQL REST endpoints: marker by id, markers by bounds, story, set, update, delete; plus the user endpoints.
- **The layout and behaviour.** Map across the top at `40vh`, story panel below; own pins green, other people's yellow; author and tag filters; private pins; CKEditor story editor; per-user file manager for photos. There is no resizable divider in the 2019 build.
- **The old zoom rule**, which is more specific than either log: pins inside the viewport, `zoom >= currentZoom - 2`, private pins hidden unless yours, pins with an empty story hidden unless yours, then `ORDER BY zoom ASC, RAND() LIMIT 20`.

Treat the archive as sensitive: `wp-config.php` contains database credentials and the user rows contain password hashes. It belongs in `various/`, which is already gitignored.

## What the two logs add

- **The Claude log** is the product specification: mobile-first, map above and Markdown editor below, draggable divider, yellow/green pins, the visible-pin count rule, MySQL + MQTT, later French and automatic translation. It ends with the right open questions (what "RBR" means, why MQTT, what a pin's zoom level means, where photos live, which translation service).
- **The DeepSeek log** is a market and cost check: the idea differs from Wikimapia/Foursquare/Yelp; use a spatial index rather than scanning rows; the real costs are Google Maps loads and database hosting; prototype on the existing Hetzner box first.

Neither log is a decision record. The archive is the only evidence of what was actually built.

## What current AllSpeak already covers

More than the 2019 notes assumed. Checked against the current runtime (2611221736) and the published curriculum:

- **Maps** — the `gmap` plugin has maps, markers, marker colour/label/id, `on click/move/zoom`, and `the bounds of` / `the edges of`. It is a direct descendant of the 2019 plugin.
- **Browser REST** — `rest get/post/put/delete`, JSON-shaped values, failure clauses.
- **Python HTTP server** — `use server`, `start … on port`, `on … request`, `the … request/path/body`, `return … with status … with type …`; CORS headers are already sent.
- **Python SQL** — `as_sql.py` supports SQLite: parameterised `sql exec`, `sql select` into a dictionary or list, transactions.
- **Python MQTT**, **browser MQTT**, `idb`, `photo`, `showdown`, Webson, modules, recordings, doc blocks.
- **No CKEditor or WYSIWYG**; `showdown` renders Markdown. The Markdown panel in the Claude log is the better fit now.

I built a throwaway API with the Python runtime, SQLite and the `server` domain. `GET /pins` returned JSON, `POST /add` inserted and re-read it, and CORS preflight answered. It works. It also exposed four things to design around:

1. `return` sends the response but does not stop the handler — a later `return` overwrites it. Put `stop` after each.
2. With the SQL plugin loaded, `get Body from Api` is swallowed by the SQL plugin's `get … from …` parser. Use `put the Api body into Body`.
3. SQL parameters are whitespace-separated atoms: `and Lat Lng Title Story`, not `and Lat and Lng …`.
4. There is no `rest` client on the Python side (browser only), and the Python HTTP server is a single-threaded WSGI app with a shared request slot and a 30-second wait.

## Recommended architecture

**Public UI, private processing, over HTTPS:**

```
hotm.eclecity.net       static AllSpeak UI   DreamHost now, Cloudflare Pages later
hotm-api.eclecity.net   Python API            Hetzner, Caddy + Uvicorn
```

Use subdomains of one registrable domain, not `github.io` for the UI and `api.example.com` for the API. Same-site subdomains keep cookies first-party; a `github.io` UI and a Hetzner API would be cross-site and modern browsers would block the session cookie. The initial choice is a DreamHost subdomain for the UI and a Hetzner A record for `hotm-api`.

**Backend: FastAPI (Python). Decided.** The user is happy for the backend to be all Python, and that removes the main constraint. FastAPI gives, out of the box, the things this app needs and the AllSpeak Python server does not: concurrent requests, multipart image upload, Argon2 password hashing, cookie sessions with exact-origin CORS, OpenAPI docs, and a clean path to PostGIS. The AllSpeak Python server is still a good option if the point is an all-AllSpeak demo; it is not the right base for a public service that may get traffic.

Either way, **keep the API contract boring**: JSON over HTTPS, cookie session, REST resources (`/pins`, `/pins/{id}`, `/media`, `/session`). That lets the backend be swapped or split later without touching the UI.

**Database: SQLite now, PostGIS later.** One Hetzner box, low write volume, 72 public pins to start. A bounding-box query on indexed `lat`/`lng` (or SQLite R*Tree) is ample. Move to PostgreSQL/PostGIS when there are real users, concurrent writers or heavy spatial queries — not before. The DeepSeek log's advice to use a spatial index is right; it does not follow that PostGIS is needed on day one.

**Photos: files on disk, metadata in the database.** `photo` resizes and strips EXIF in the browser; send the result as base64 JSON for the MVP (the browser `rest post` sends JSON, not multipart) and write bytes in FastAPI. Serve resized images from Caddy or object storage. Do not put images in SQLite.

**Map: OpenStreetMap via a new AllSpeak `osm` plugin. Decided.** `gmap` works, but Google's dynamic-map free tier is 10,000 loads a month and then roughly $7 per 1,000; a public mobile app can reach that. Leaflet with OpenStreetMap tiles has no per-load bill and no API key. The plugin is `ui/js/osm.js`, deliberately mirrors the `gmap` vocabulary, and accepts replacement tiles and attribution for a paid provider later. The public OSM tile service is for light use; a site with real traffic should move to MapTiler, Stadia, Thunderforest or self-hosting.

**Transport: REST for v1; MQTT only for live updates, later.**

- Every operation in the spec is request/response: load the pins in the viewport, read a story, create/edit/delete a pin, upload a photo, log in. HTTP is the natural fit, and the browser `rest` vocabulary already speaks it.
- Photos, auth and error handling are all easier over HTTP. MQTT payloads are small, connection lifecycle is another thing to manage, and request/reply has to be rebuilt with correlation ids.
- The one thing MQTT does better is server push: "a new pin appeared near you" without polling. Add that in a later milestone as a notification channel alongside REST, not as the request path.
- If live updates are a day-one requirement, use MQTT for server→client events only, and keep all writes on REST.

**Auth: cookie session, not a bearer header.** AllSpeak's browser `rest get` sends `credentials: include` but cannot set custom headers, so a cookie is the natural fit. In FastAPI, use `HttpOnly; Secure; SameSite=Lax`, allow exactly the UI origin with `Access-Control-Allow-Credentials: true`. That also fixes the current server domain's `Access-Control-Allow-Origin: *`, which cannot be combined with credentials.

**RBR's login is not suitable here.** Its `auth.php` is a device-pairing scheme: a controller MAC address plus a six-digit generated password, stored in plain text in a JSON file, with a persistent token for the device. That fits one household controller; it does not fit a public multi-user site. Use email + password with Argon2id, a signed session cookie, and email verification/password reset in the accounts milestone.

## Gaps to decide or work around

| Gap | Effect | Workaround / proposal |
|---|---|---|
| No drag/pointer events for a splitter | The requested draggable map/story divider | Small JS/CSS plugin, or CSS `resize` on the panel for v1 |
| No binary file write in the Python runtime | Photo upload needs bytes | FastAPI endpoint in the recommended stack; base64 JSON for MVP |
| `rest get` cannot send headers | Bearer-token auth would need a patch | Cookie session (recommended), or a small REST plugin change |
| `as_sql` is SQLite-only | PostGIS/MySQL not available through it | FastAPI + SQLAlchemy/GeoAlchemy when needed |
| HTML stories, not Markdown | 16 legacy stories are CKEditor HTML | Convert with Turndown, or keep sanitised HTML |
| AllSpeak runtime loaded from `allspeak.ai` | An upstream change can break a live site | Pin a version or vendor the runtime/plugins on the UI host |
| Google Maps billing | Cost grows with traffic | Referrer-restricted key + billing alert, or Leaflet/OSM |

## First build (implemented and deployed)

This milestone proved the whole path — public page, Hetzner API, CORS, real data — before accounts or editing. It is live at `https://hotm.eclecity.net` against `https://hotm-api.eclecity.net`, and can also be run locally.

1. **Repo skeleton.** `ui/` for the static site, `api/` for FastAPI, `legacy/` for the recovered scripts and seed data, `docs/`, `conversation/`. Add `.allspeak-init` (`lang: en`, `runtime: js`, name `hotm`, type `gui`).
2. **API.** `/health`; `GET /pins?north=&south=&east=&west=&zoom=` returning the old rule; `GET /pins/{id}`; SQLite schema `users/pins/tags/pin_tags/media`; seed the 72 public legacy pins.
3. **UI.** A Webson layout with the map on top and the story panel below; the `osm` plugin; `rest get` the pins for the current bounds; markers coloured by ownership (all yellow until auth exists); click a marker to show its title/story in the panel. Legacy HTML and new Markdown both render.
4. **Deploy.** UI to the DreamHost subdomain; API to Hetzner behind Caddy with TLS; verify from a phone, including CORS and the tile requests.
5. **Then** accounts, create/edit, photos, the divider, topics, and only then live updates.

This order is deliberate: it settles the deployment and CORS questions (the two things that are painful to discover late) while the app is still read-only.

## Milestones after the skeleton

1. **Accounts — done.** Register, verify by email, login, logout, `/me`, password reset; Argon2; signed session cookie. A legacy author who registers with the same address claims their old pins.
2. **Create and edit — done.** Click map → title → Markdown story; save; delete own; private flag; own pins green. Markdown is rendered and sanitised by the API. Empty pins older than 30 days are removed lazily when pins are read.
3. **Photos — largely done.** A browser upload plugin resizes and strips EXIF.
   Uploads are for the site editor only: the route is hidden from the API,
   origin-gated, and capped at 50 photographs and 20 MB per account; API-created
   pins take image URLs instead. Story rows place a picture full width, beside
   text, or centred. Thumbnails and a media library remain.
4. **Discovery** — the level-by-level pin selection, stable random sample, adjustable cap, **More pins** button and viewport-scoped tag filters are done. Remaining: author filter, tag discovery beyond the top 20 (see below), and full-text search.
5. **Mobile polish** — PWA install and offline shell done; draggable divider, portrait handling and safe areas remain.
6. **Live and languages** — optional MQTT/SSE updates; French UI; translation cache.
7. **Public API — started.** Two unauthenticated reads: `/public/pins` (id,
   title and, near a centre, distance for a stored-zoom band, with tags —
   including negations — named areas (`country:italy`, `state:tuscany`), a
   viewport, a radius, creation/update date ranges, language, story presence,
   multi-key sorting and offset paging) and
   `/public/pins/{id}` (title, author, tags, dates, full Markdown story and
   typed rows). Private and suspended pins stay hidden, and any browser origin
   may call them. The organisation-facing place model and API narrative is
   `ui/reference.html`, reached from the **Reference & API** tab on the manual
   and the **Help & reference** button; the desktop search lab at
   `ui/search.html` exercises the filters, keeps the last form and can preload
   the browser's current position or a copied pin location. Next: decide
   whether the surface needs
   a versioned path, paging beyond the 1000-pin cap, and an API key or rate
   limit if third-party traffic warrants one. The first write surface is now
   `POST /v1/pins` with a personal access token and a same-place guard.

## Decisions taken (2026-12-09)

1. **Backend**: FastAPI, not AllSpeak Python. The UI remains AllSpeak.
2. **Map**: OpenStreetMap through the new `osm` plugin, not Google Maps.
3. **Host**: DreamHost subdomain `hotm.eclecity.net` first; Cloudflare Pages is the later move. API at `hotm-api.eclecity.net` on Hetzner.
4. **Auth**: email + password with Argon2id and a secure session cookie. RBR's device-pairing scheme does not fit a public site.
5. **Legacy content**: imported. 72 public pins, 15 public stories, 32 photographs, 3 attribution-only authors, 39 tags on those pins (51 tag rows in the archive). The archive’s one private pin (“Our house in Apricale”) and its two photographs are deliberately withheld from the public seed; they remain in `various/`.

## Future — tag discovery at scale

The filter bar offers the 20 most-used tags in the current view. If the app gains enough tags that the wanted one is outside that shortlist, add a **More tags…** button that opens a longer, searchable popup and a field to type a tag name directly. That is how a reader would find every Lidl, for example, when `lidl` is not in the top 20. `GET /tags?limit=` already takes a larger page; the next pieces are a search parameter on the API and the popup UI. Keep the top 20 as the quick list.

## Still to decide

- The exact password-reset and email-verification flow (SMTP provider or magic links).
- Whether a pin's `private` flag stays private-only, or becomes "unlisted" (visible by link).
- Whether to keep the OSM public tile service at launch or move to a paid provider immediately.
