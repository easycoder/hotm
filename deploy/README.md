# Deploying Here On The Map

The public page and the service live on different machines:

| Piece | Where | Address |
|---|---|---|
| AllSpeak UI | DreamHost subdomain | `https://hotm.eclecity.net` |
| FastAPI service | Hetzner (`rbrheating.duckdns.org`, `89.167.127.185`) | `https://hotm-api.eclecity.net` |
| SQLite + media | Hetzner disk | `/srv/hotm/data` |

The two addresses are subdomains of `eclecity.net`, so the session cookie stays
first-party. Do not run the UI from `github.io` while the API is on
`eclecity.net`: browsers treat that as cross-site and block the cookie.

Cloudflare Pages can replace DreamHost later; only `ui/config.production.json`
and the CORS origin change.

## 1. The DNS record is the “subdomain”

`eclecity.net`'s DNS is at DreamHost, not Hetzner. A subdomain is just a DNS
record; Hetzner only has to answer for the name once the record points at it.

In the DreamHost panel:

1. **Domains → DNS**, choose `eclecity.net`.
2. Add a record:

   | Field | Value |
   |---|---|
   | Type | `A` |
   | Name | `hotm-api` |
   | Value | `89.167.127.185` |
   | TTL | `300` (five minutes) |

3. Do **not** add `hotm-api` as a DreamHost *subdomain*. That creates a web
   vhost on DreamHost (`173.236.136.111`), not a record pointing at Hetzner.
   The UI subdomain `hotm` is the only one that belongs on DreamHost.

**Make sure the DNS page is for `eclecity.net`, not for
`hotm.eclecity.net`.** The subdomain has its own DNS page in the panel, whose
`@` record is `173.236.136.111`; a record added there becomes
`hotm-api.hotm.eclecity.net` and will never be used. The parent zone's `@`
record is `173.236.136.72`, and its list includes the `hotm` record. If the
page you are looking at shows `@ → 173.236.136.111`, go up to the domain
selector and choose `eclecity.net`.

Check both from the laptop before adding anything:

```bash
dig +short A eclecity.net          # 173.236.136.72
dig +short A hotm.eclecity.net     # 173.236.136.111
```

Then check the new record from the laptop:

```bash
dig +short hotm-api.eclecity.net
# 89.167.127.185
```

Wait for that answer before running Certbot. The rest of the server setup can
be done first.

## 2. One-time Hetzner setup

The box already runs Ubuntu 24.04 with nginx and Certbot for
`rbrheating.duckdns.org`, so nginx stays and the API gets its own site block.
Run these as root over SSH.

```bash
adduser --system --group --home /srv/hotm hotm
mkdir -p /srv/hotm/api /srv/hotm/data/media
chown -R hotm:hotm /srv/hotm
```

Create `/srv/hotm/api/.env` with a fresh secret:

```bash
SECRET=$(openssl rand -hex 32)
tee /srv/hotm/api/.env >/dev/null <<EOF
HOTM_DB=/srv/hotm/data/hotm.db
HOTM_MEDIA_DIR=/srv/hotm/data/media
HOTM_PUBLIC_API_URL=https://hotm-api.eclecity.net
HOTM_UI_ORIGIN=https://hotm.eclecity.net
HOTM_UI_URL=https://hotm.eclecity.net
HOTM_HTTPS_ONLY=1
HOTM_SECRET=$SECRET
HOTM_MAIL_FROM=no-reply@hotm.eclecity.net
HOTM_MAIL_LOG=/srv/hotm/data/mail.log
EOF
chown hotm:hotm /srv/hotm/api/.env
chmod 600 /srv/hotm/api/.env
```

The deploy script in the next section uploads `api/`; the `.env`, the database
and the media are excluded from that sync on purpose.

## 3. Deploy the API

Install the service unit first, without starting it yet:

```bash
scp deploy/hotm-api.service root@rbrheating.duckdns.org:/etc/systemd/system/hotm-api.service
ssh root@rbrheating.duckdns.org 'systemctl daemon-reload'
```

Now deploy from the project root on the laptop:

```bash
./deploy/deploy-api.sh
```

That reads `deploy/deploy-api.conf` (gitignored), which for this box is:

```bash
HOTM_HOST=rbrheating.duckdns.org
HOTM_USER=root
HOTM_PATH=/srv/hotm/api
```

It syncs `api/`, creates `/srv/hotm/api/.venv` if needed, installs the
requirements, restarts the service and prints its status.

Because the sync runs as root, give the tree back to the service user, enable
the service at boot, and copy the legacy photographs into the writable media
directory once:

```bash
ssh root@rbrheating.duckdns.org 'chown -R hotm:hotm /srv/hotm'
ssh root@rbrheating.duckdns.org 'systemctl enable --now hotm-api'
ssh root@rbrheating.duckdns.org \
  'cp -rn /srv/hotm/api/seed/media/. /srv/hotm/data/media/ && chown -R hotm:hotm /srv/hotm/data'
```

`cp -n` leaves later uploads alone.

Check the service locally on the server:

```bash
ssh root@rbrheating.duckdns.org 'curl -sS http://127.0.0.1:8000/health'
# {"ok":true,"pins":73,...}
```

## 4. nginx and TLS

Install the site block:

```bash
scp deploy/nginx-hotm-api.conf root@rbrheating.duckdns.org:/etc/nginx/sites-available/hotm-api
ssh root@rbrheating.duckdns.org \
  'ln -sf /etc/nginx/sites-available/hotm-api /etc/nginx/sites-enabled/hotm-api && nginx -t && systemctl reload nginx'
```

Once `dig +short hotm-api.eclecity.net` returns the Hetzner IP, ask Certbot for
the certificate and the HTTP-to-HTTPS redirect:

```bash
ssh root@rbrheating.duckdns.org 'certbot --nginx -d hotm-api.eclecity.net --redirect'
```

Certbot edits `/etc/nginx/sites-available/hotm-api` to add the 443 listener and
the redirect. The existing `rbrheating.duckdns.org` site is untouched.

**After Certbot has run, edit the server copy in place.** The
`deploy/nginx-hotm-api.conf` in the repo is the pre-TLS template; copying it
over the server file again removes the certificate lines and the HTTPS
redirect. Change `/etc/nginx/sites-available/hotm-api` directly, then
`nginx -t && systemctl reload nginx`.

If Certbot fails, the usual causes are DNS not yet propagated or port 80 not
reachable from outside. This box already serves 443 for another name, so the
firewall is not the likely cause.

## 5. Verify

```bash
curl https://hotm-api.eclecity.net/health
curl 'https://hotm-api.eclecity.net/pins?north=60&south=35&west=-10&east=20&zoom=4&limit=2'
```

`/health` reports `"pins": 73` on a freshly seeded database: 72 public pins plus the private Apricale pin. The first pin read then sweeps empty pins older than 30 days, leaving 16 in the current archive. Open
`https://hotm.eclecity.net`, allow the tile requests, and check that pins
appear and clicking one fills the panel.

If the browser console reports a CORS error, `HOTM_UI_ORIGIN` in
`/srv/hotm/api/.env` does not exactly match the page's origin. Fix it and:

```bash
ssh root@rbrheating.duckdns.org 'systemctl restart hotm-api'
```

## 6. Mail

The production box has no MTA. Rather than store an SMTP password for a mailbox
that may not exist, the UI subdomain carries a small relay,
`ui/send-mail.php`, which uses DreamHost's working `mail()`. The API calls it
with a shared secret.

Create the secret once on DreamHost, outside the web root:

```bash
SECRET=$(openssl rand -hex 32)
printf '%s' "$SECRET" | ssh eclecity@eclecity.net \
  'umask 077; cat > /home/eclecity/hotm-mail-secret.txt'
```

Add the same values to `/srv/hotm/api/.env`:

```bash
HOTM_MAIL_URL=https://hotm.eclecity.net/send-mail.php
HOTM_MAIL_SECRET=<the same secret>
HOTM_MAIL_FROM=no-reply@hotm.eclecity.net
HOTM_MAIL_LOG=/srv/hotm/data/mail.log
```

Then `systemctl restart hotm-api`. The endpoint refuses any request without
the secret; keep the secret file mode 600 and out of git.

To test delivery without creating an account:

```bash
SECRET=$(cat /path/to/the/secret)
curl -sS -X POST https://hotm.eclecity.net/send-mail.php \
  -H "X-HOTM-MAIL-Secret: $SECRET" \
  -H 'Content-Type: application/json' \
  -d '{"to":"you@example.com","subject":"HOTM mail test","body":"If this arrived, mail works."}'
```

`{"ok":true}` means DreamHost accepted the message for delivery, not that it has
landed; check the inbox and the spam folder.

To move to SMTP instead, set `HOTM_SMTP_HOST`, `HOTM_SMTP_PORT`,
`HOTM_SMTP_USER`, `HOTM_SMTP_PASSWORD` and optionally `HOTM_SMTP_SECURITY`
(`starttls`, `ssl` or `none`), then remove `HOTM_MAIL_URL`. The relay can then
be deleted from the UI host.

## 7. Future deploys

The UI:

```bash
./deploy/deploy-ui.sh
```

The API:

```bash
./deploy/deploy-api.sh
```

Both read their gitignored `deploy/deploy-ui.conf` and
`deploy/deploy-api.conf`. `deploy-ui.sh` copies `ui/` and then writes
`ui/config.production.json` to `config.json` on DreamHost, so the page calls
the Hetzner API rather than `localhost`.

## 8. Things to know

- **`/media` is deliberately two nginx locations.** `location = /media`
  proxies the map page's upload POST; `location /media/` serves stored files
  with a long cache. Collapsing them into a single `/media/` location makes
  nginx redirect the POST to `/media/` and breaks the editor's upload.
- **OpenStreetMap tiles are the default** because they need no key. The public
  `tile.openstreetmap.org` service is for light use and has a usage policy; a
  site with real traffic should use a provider (MapTiler, Stadia, Thunderforest)
  or self-host. The plugin accepts a replacement through
  `set the tiles of Map to …` and `set the attribution of Map to …`.
- **SQLite** is a single file at `/srv/hotm/data/hotm.db`. Back it up with
  `sqlite3 hotm.db ".backup /srv/hotm/backups/hotm-$(date +%F).db"`; do not copy
  it while writes are happening without the backup command.
- **Photos** live in `/srv/hotm/data/media` and are served by the API. Include
  that directory in the backup.
- **The session secret** must be stable across restarts or everyone is logged
  out on deploy. Keep `.env` out of git.
- **The private Apricale pin** lives in `api/seed/legacy-private.json`, which is
  gitignored and therefore absent from a fresh clone. When it is present in
  the deploying checkout, `deploy-api.sh` uploads it, and the API imports it
  once into the database. Deleting the pin in the app does not bring it back:
  the `meta` table records the import. To re-import deliberately, delete the
  `private_seed_imported` row and restart.
- **HTTPS is required for the secure cookie.** `HOTM_HTTPS_ONLY=1` is set in
  the production `.env`.
- **Caddy is not installed on this box.** `deploy/Caddyfile` is kept for a
  server that uses Caddy; this one uses `deploy/nginx-hotm-api.conf`.
- **Empty pins** are deleted when pins are next read once they are older than
  `HOTM_EMPTY_PIN_DAYS` (default 30) and have no story. Set the variable to `0`
  in `.env` to switch the sweep off.
- **Pin selection** uses `HOTM_PIN_LIMIT` (default 40) and
  `HOTM_ZOOM_WINDOW` (default 0: ignore lower zooms). The UI also reads `limit`
  from `config.json`; keep the two in step.
- **The PWA shell** is `ui/sw.js`, cached under `hotm-shell-v7`. When the shell
  changes, bump that constant so installed clients discard the old copy. The
  Apache rules keep `sw.js` and `manifest.webmanifest` uncached. The AllSpeak
  runtime (`allspeak.ai/dist/allspeak.js`) is cached cross-origin so the shell
  still opens offline; pins and tiles still need the network.
