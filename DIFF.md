# Change

**Restart your local API** (the live one is already updated). Two unauthenticated public read endpoints now sit under `/public`, and `public_api_demo.py` asks them questions from the terminal.

- `GET /public/pins?min_zoom=&max_zoom=&tags=&limit=` returns `{pins: [{id, title}], total}`. The lower zoom is inclusive, the upper exclusive; tags are any-of; omit `limit` for all matches (up to 1000). Private and suspended pins are excluded.
- `GET /public/pins/{id}` returns title, author, zoom/location, tags, dates, the full Markdown story and the typed rows. Private and suspended pins answer 404.
- Both allow any browser origin (`Access-Control-Allow-Origin: *`, no cookies) and appear in `/docs`.

Live check: 194 country pins are listed at zooms 3–9, Leeds 42 and Australia 75 return their text, and the demo script prints both. 58 API tests pass.
