# Change

**Reload the page (or close or reopen the installed app).** The viewer's footer buttons all share one height now.

- The footer stretches its buttons to the tallest row, keeps each label on one line, and wraps onto extra rows instead of shrinking a button until its text wraps into a taller box.
- No API change. 49 API tests pass; `asdoc-check` is clean. Local check at 390px: signed-out and owner footers all measured 33px high.
