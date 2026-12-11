# Change

**Reload the page (or close or reopen the installed app).** An owner can now delete a suspended pin.

- The orange warning explains that editing and moving are blocked but deletion is allowed; **Delete** appears for the owner.
- Deleting a suspended or reported pin closes every open/pending report for it: status becomes dismissed, `resolved_at` is set, `pin_id` becomes null, and each reporter gets a standard internal message from the owner saying the pin was deleted.
- 50 API tests pass; `asdoc-check` is clean. Local UI check: delete was offered on an orange suspended pin, the pin disappeared, its report became dismissed and the reporter's message arrived.
