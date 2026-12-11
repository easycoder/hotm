# Change

**Reload the page (or close and reopen the installed app).** The pin viewer now has a **Show on map** button.

- Tapping it closes the story and centres the map on the pin that was being viewed, keeping the current map zoom. After following a link to another pin, it centres that new pin.
- The button hides while loading or editing and is translated. No API change.
- 49 API tests pass; `asdoc-check` is clean. Local check: the marker's anchor landed at the map centre and the zoom readout was unchanged.
