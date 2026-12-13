# Change

**Deploy the API and UI, then reload.** New pins and moved pins are capped at zoom 19, the mobile blank map at 19 is fixed, and the browser Back button closes an open pin.

- Zoom 19 is now the app limit: pin create/update validation, the map plugin, the move box and the search form use it. The public read API still defaults to `max_zoom=23` so the five legacy pins stored at level 20 remain readable.
- Mobile blank map: Leaflet's `detectRetina` made a 2× device request z20 at map zoom 19, but the standard OSM tiles stop at 19, so no tiles loaded. Retina tile detection is removed; a DPR-2 test now loads z19 tiles at zoom 19.
- Browser history: opening a pin pushes a state carrying its id, Back closes it to the previous view, and Forward reopens it. The URL is unchanged, so refreshing still opens the map. The Close button uses the same history path.
- The page now requests `js/osm.js?v=7`: Apache caches JS immutably for a year, so the old URL kept serving the retina build even after the file changed. The service worker is bumped to `hotm-shell-v35` and treats `osm.js` as network-first.
- Pin fill colour now has two ramps: your pins run from pale green at zoom 2 to dark green at 19; other people's pins run from pale yellow to dark yellow. Suspended pins stay orange. The bottom-left legend shows both ramps with 2 and 19 at the ends.
- Touch screens use two taps: the first shows a title label just above the pin (no overlap), the second closes it, and tapping the label opens the viewer. A mouse click still opens the viewer directly.
- The pin title no longer carries the author after an em dash. A separate smaller, lighter `Pinned by: Name` line sits under the title; it is hidden for admin-owned pins with no author. The label is translated for all six languages.
- The user guide notes these behaviours.

87 API tests pass. Browser checks: Back/Forward and Close behave correctly; a 390-px DPR-2 viewport loads tiles at zooms 18 and 19; and the two colour ramps and legend render without errors. `asdoc-check` reports 0 errors; three `@verified` markers are stale and need a fresh review.
