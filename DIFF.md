# Change

**Reload the page (or close or reopen the installed app).** Move now starts with the pin's current location already loaded, so changing only the zoom and tapping **Done** works without tapping the map.

- The Move view preloads the pin's latitude and longitude; **Done** saves them again and applies any new zoom. No more spurious “could not be moved” error.
- No API change. 49 API tests pass; `asdoc-check` is clean. Local check: changing zoom from 19 to 10 without a map tap saved zoom 10 and kept the location unchanged.
