# Change

**Deploy and reload. Pins carry tags you can filter by, and the archive's ordinary pins are grouped under `street`.**

- One to five tags per pin: the API rejects none or more than five. Untagged legacy rows get `story`; country pins get `country`; every non-country pin gets a one-off `street` tag.
- Two archive pins already held five tags, so the backfill dropped their last tag to stay within the cap: "medieval" from *Parco Valentino and Borgo Medievale*, "san nicolo" from *Bajardo San Nicolò church*. The originals remain in `seed/legacy.json`.
- `GET /pins?tags=a,b` matches any of the tags (OR). The UI has a filter bar (All plus every tag in use), stores the selection in `hotm.tags`, and sends it on every scan until All is pressed.
- New pins prompt for tags (default `story`); the editor has a Tags field and refuses to save it empty.
- Tests: 30 pass.
