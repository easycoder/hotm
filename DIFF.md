# Change

**Reload the map and the search lab.** An open pin now has one **Manage** button at the bottom; its menu holds Move, Edit story, Copy location and Delete. **Copy location** copies `latitude, longitude`, and the search lab's new **Paste location** button, next to **Use my location**, reads that pair.

- Only a pin you can edit shows Manage. Move and Edit are hidden for a suspended pin unless you are an admin; Delete and Copy location remain.
- The menu closes on a choice, on its transparent backdrop, or when the footer changes. `ui/js/locate.js` gains `paste location giving Latitude and Longitude`; a refused clipboard permission is reported in the search status line.
- Added `manage` and `copyLocation` strings for all six languages, and updated the manual's footer steps. Service worker is `hotm-shell-v22`. No API change.
- 68 API tests pass and both AllSpeak files are clean under `asdoc-check`.
