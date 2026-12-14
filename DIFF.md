# Close returns directly to the map

**Action:** deploy the UI and hard-refresh; the service-worker cache is `hotm-shell-v62`. No API change.

- Close now sets a map-return flag and lets the history handler skip every pin and sheet entry until the base map entry, then closes. Browser Back still steps through pin history one entry at a time.
- Show on map uses the same Close path, so it also returns to the map.
- The user guide explains the difference between Close and the browser Back button.
- Checks: all scripts compile; browser tests covered Close from a real pin, Close across nested pin and cluster history entries, Show on map, Close after reopening, and browser Back stepping through the pins.
