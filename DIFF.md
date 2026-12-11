# Change

**Reload the page (or close and reopen the installed app).** The tag filter now sits below the map, and the opening line explains how to use it.

- The page order is now banner, map, divider, tag filter, story panel. The filter still disappears when a pin or the editor opens, so the story keeps the whole panel.
- The tagline in all six languages now says "Choose topics or tap All, then tap a pin to read its story." The manual says the tags are below the map.
- No API change. 46 API tests pass; `asdoc-check` is clean. Desktop and mobile checks show the filter under the map, wrapping on the phone, and hiding/returning with the pin viewer.
