# Change

**Reload the map once** (hard-refresh if the old Help label sticks). The help button now says **Help & reference**, and the manual has two tabs: **User guide** and **Reference & API**.

- `ui/reference.html` is the organisation-facing reference: what HOTM is, the pin/zoom model, publishing by hand or with an AI/script, the full public and signed-in API, story rows, photographs, tags, a bulk-import recipe, content rules and the complete endpoint list.
- `ui/manual.html` keeps the user guide, gains the tab switch and a link for organisations, and both pages share the new `ui/docs.css`.
- `sw.js` caches the new pages under `hotm-shell-v18`; `.htaccess` serves the docs with `no-cache`.
- The API now enforces the 1000-pin cap when `/public/pins` omits `limit`, as the reference says.

58 API tests pass. Live `/public/pins` still returns 194 country pins; both documentation pages, the CSS and the new Help label are deployed.
