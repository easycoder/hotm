# Change

**Reload the page (or close and reopen the installed app).** The AI splash now has a versioned filename, so old image caches cannot keep showing the previous picture, and the map has a **Send a message** contact form.

- The splash is now `splash-2026.jpg`; `index.html` and the service worker use it, and the old `splash.jpg` stays as a fallback for already-cached pages. Splash images and `manual.html` are sent `Cache-Control: no-cache`, and the shell is at `v17`.
- **Send a message** sits beside **How to use this map** under the map. It opens a panel with a text box and **Send**; the message is stored in the API and emailed to the map's owner (the first admin, or `HOTM_ADMIN_ALERT_EMAIL`). There is a 2000-character limit and a rate limit of three messages per ten minutes.
- The API has `POST /messages` and an admin-only `GET /admin/messages` for the last 50 stored messages. A `pin_id` is accepted for the future pin-owner message, but the UI does not send one yet.
- The manual's "If something goes wrong" section now tells readers to tap the button.
- API tests: 39 pass. `asdoc-check` clean. Live: panel opens and validates, a test message was stored and relayed, and the new cache headers and `v17` shell are live.
