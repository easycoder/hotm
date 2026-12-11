# Change

**Reload the page (or close and reopen the installed app).** The pin viewer now shows the pin's zoom beside its number.

- The line reads e.g. **Pin #63 · Zoom 19**. It uses the zoom stored on the pin, so pins with identical zooms now show that at a glance. **Copy** still copies only the numeric pin ID.
- No API change. 49 API tests pass; `asdoc-check` is clean. Local/live check: opening a pin showed its number and stored zoom.
