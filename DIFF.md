# Change

**Reload the page (or close and reopen the installed app).** The **Account** dialog now also changes the display name.

- A **Display name** section at the top of the dialog shows the name used on pins and in the account bar, with **Save name**. Empty names and names over 80 characters are refused; display names remain non-unique.
- `POST /auth/name` updates `users.name`. Pins pick up the new author name on their next read.
- The manual and `README` list the display name among the details the dialog changes.
- 46 API tests pass; `asdoc-check` is clean. Locally checked: the field is filled from the account, empty is refused, a save updates the feedback and the account bar.
