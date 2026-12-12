# Change

**Restart the API and reload the reference.** `/public/pins` now accepts named-area filters such as `country=Italy`.

- Any query parameter not already defined is an area filter: `country=Italy`, `state=Tuscany`, `county=Yorkshire`, `ward=Centro`. They combine with AND; one value per level, up to five.
- A pin matches when tagged `country:italy` (preferred), `italy`, `country=italy`, both `country` and `italy`, or when it is the entity pin tagged `country` and titled Italy. It is a tag lookup, not a boundary lookup.
- The country pins and the archive's local pins now carry country, state or county tags, so `country=Italy`, `state=Tuscany` and `county=West Yorkshire` return places; legacy country titles without the flag emoji are tagged `country` too. New pins need the tag (documented).
- The reference has the parameter, the convention and recipes; the demo client accepts `--area country=Italy`.
- 68 API tests pass. API and UI are deployed.
