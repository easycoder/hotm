# Change

**Reload the page (or close and reopen the installed app).** The map now remembers its exact centre and zoom before the story viewer, the editor or the guide takes over, and returns to the same view afterwards — including after a reload or a trip to the guide.

- A new `SaveMapView` routine reads the live centre and fractional zoom, stores them as `hotm.latitude`, `hotm.longitude` and `hotm.zoom`, and copies them onto the map's own record. `show Map` restores that record, so closing a pin used to jump back to the page-load view and then overwrite the saved place; it no longer does.
- The viewer, the editor and **How to use this map** all save the view before they open. A settled pan or pinch saves it too.
- The service-worker shell is now `v16`, so an installed app discards the old cached page.
- Verified locally and live: pan/zoom, open and close a story, reload, and a guide round-trip all return to the same centre and zoom. The editor route was verified locally. `asdoc-check` reports no errors or warnings.
