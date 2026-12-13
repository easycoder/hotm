# Change

**Deploy the UI and reload.** Opening a pin now adds a browser-history entry, so Back closes the pin and returns to the previous view (usually the map); Forward reopens it.

- Marker clicks, story links and newly created pins push a small history state carrying the pin id; the URL is left alone, so a refresh still opens the map. The Close button now steps history back, and `on browser back` restores either the map or the previous pin.
- A base history entry is set at startup, so the first Back does not leave HOTM. Once the pin is closed, the next Back follows normal browser history.
- The user guide mentions the behaviour, and the service worker is bumped to `hotm-shell-v30`.
- This step is UI-only. If the token update route from the previous step is not deployed yet, restart the API as before.

86 API tests pass. Browser check: Back closed the pin, Forward reopened it, the Close button closed it, and there were no page errors. `asdoc-check` reports 0 errors; the same two `@verified` markers remain stale.
