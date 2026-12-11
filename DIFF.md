# Change

**Reload the page (or close and reopen the installed app).** Your pins now have a **Move** button.

- **Move** opens a one-pin map at that pin's stored zoom, with a **Done** and **Cancel** bar below. Tap the map any number of times to move the marker, and zoom freely while doing so. **Done** saves the new latitude, longitude and zoom; **Cancel** discards the move and restores the previous map centre and zoom.
- While moving, other pins, the filters and the story panel are hidden; the map keeps its zoom controls. The Move view is available only on your own pins.
- 49 API tests pass (the existing update endpoint saves the new coordinates and zoom); `asdoc-check` is clean. Local checks: the one-pin view appeared, repeated map taps moved the marker, zooming out then **Done** saved zoom 18, and **Cancel** left the database and map unchanged.
