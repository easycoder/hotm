# Change

**Reload the map.** The country layer now has all 194 UN member pins.

- `countries.json` was regenerated from the open sources and the 176 missing countries were imported; the 18 that already existed were left alone and retagged.
- `countries-todo.md` is fully ticked. No schema or API change.
- 51 API tests pass. Production now has 209 pins, 194 of them carrying the `country` tag; Afghanistan, Vatican City and the United States samples render with their facts, subdivisions and Wikipedia links.
