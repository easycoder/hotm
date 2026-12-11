# Change

**Reload the page (or close and reopen the installed app).** A suspended pin is now visible to its owner, with an orange marker and a warning.

- The owner's map includes the suspended pin in orange. Opening it shows a warning that other readers cannot see it and that editing, moving and deleting are blocked until the admin resolves the report. The ID and owner-only zoom still show.
- Everyone else still gets 404 for the pin, and tag/map lists exclude it.
- 49 API tests pass; `asdoc-check` is clean. Local check: the owner saw the orange marker and warning, with Edit/Move/Delete hidden; a signed-out request returned 404.
