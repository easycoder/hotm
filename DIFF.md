# Change

**Restart the API and reload the map once.** There is a new desktop search lab at `search.html`, linked from the Reference, and the public CORS policy now supports the browser's credentialed reads.

- `ui/search.html` + `ui/search-main.allspeak` + `ui/search.css` give a desktop form for zoom, tags, named areas, radius, dates, language, story presence, sort, limit and offset; a results table; a detail panel; a remembered last search; and copy-as-API-URL / copy-as-curl.
- The public CORS middleware now echoes the caller's origin and allows credentials, because AllSpeak `rest get` always sends them. The public routes never read the session, so this exposes only public data. The rest of the map is unchanged.
- The Reference links to the lab; the service worker is `hotm-shell-v20` and the search assets are `no-cache`.
- 68 API tests pass. Local end-to-end: `country=Italy` restored from storage, seven matches (three shown), a detail click, and a radius + tag + date + `has_story` query all worked.
