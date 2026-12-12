# Change

**Restart the API and reload the reference.** `/public/pins` is now a full public search.

- Filters: the stored zoom band, tags with negation (`store,-country`; any number of `-tag` exclusions), viewport bounds, `near_lat`/`near_lng` with `radius_m` or `radius_km`, `created_after`/`created_before`, `updated_after`/`updated_before`, `lang` and `has_story`.
- A radius result carries `distance_m` and defaults to nearest first. `sort` takes a comma-separated set of keys (`zoom`, `title`, `created`, `updated`, `distance`), each optionally prefixed with `-`; `limit` and `offset` page the result. The response now includes `offset` and `limit`.
- The reference page and API README have the parameter table and search recipes; the demo script's tag field accepts negations.
- 67 API tests pass. API and UI are deployed.
