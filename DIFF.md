# Change

**Reload the page (or close and reopen the installed app).** The zoom and location readouts now sit under the map, right-aligned, and disappear with it; the banner is left with language and account controls.

- The readout is a strip directly below the map, before the divider and tag filter. `#page.viewing` hides it along with the map, so a story still gets the whole panel.
- On phones the `@username` handle is hidden in the banner, so the language select and account controls share one line; the handle remains in the **Account** dialog.
- 48 API tests pass and `asdoc-check` is clean. Checked at 390px: the readout sits under the map and hides in the viewer; the signed-in controls sit on one line.
