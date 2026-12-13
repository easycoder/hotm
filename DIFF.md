# Inbox extraction backed out; Messages restored

**Action:** deploy and reload the UI. No API change.

- I attempted a Messages inbox module, but its setup/load boundary left the overlay unopened. I restored the working parent inbox code and removed the module.
- Account, Viewer and Reports remain extracted modules.
- `hotm-main.allspeak` is 4,676 lines; Account 570, Viewer 311, Reports 292.
- Browser checks: Messages opens from the account bar and closes; a new pin with an image and Text row still saves.
- 91 API tests pass; `asdoc-check` reports 0 errors with three stale `@verified` markers.
- Cache version: `hotm-shell-v56`.

The story panel/editor is still the remaining large boundary and needs the command/event design rather than a direct module send.
