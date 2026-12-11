# Change

**Reload the page (or close or reopen the installed app).** The Move view now has a **Zoom** text box.

- The box is pre-filled with the pin's current zoom. Type a whole number from 0 to 22 and tap **Done** to set the pin's zoom; clear the box (or leave it empty) to keep the existing zoom. An invalid entry shows a message and saves nothing.
- The map's zoom controls now only change the working view; they no longer decide the pin's stored zoom. After a successful **Done**, the map returns at the pin's resulting zoom so the moved pin remains visible.
- 49 API tests pass (the update endpoint already accepts zoom); `asdoc-check` is clean. Local checks: empty kept 19, `25` was refused, and `10` saved and returned the map at zoom 10.
