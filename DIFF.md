# Change

**Reload the page (or close and reopen the installed app).** The tag filter now follows the current map view instead of listing tags from the whole site.

- `GET /tags` accepts the same `north/south/east/west/zoom` as `/pins`. With bounds it counts the candidate pins the view can show, before the 40-pin sample, and includes the reader's own private pins. Without bounds it remains the global popularity list.
- The UI refreshes the filter chips after every pin scan. The 20 viewport tags fill the first chip slots; an active tag that drops out of the top 20 is appended in a spare slot, so its filter control never disappears. The chips are fixed slots created once, keeping their click handlers through refreshes.
- The editor's popular-tag picker still uses the global 20, so it does not move with the map.
- 48 API tests pass; `asdoc-check` is clean. Locally checked: Leeds shows Leeds tags, selecting `leeds`, moving to Turin keeps the dark `leeds` chip, and **All** clears it; the editor picker still shows 20.
