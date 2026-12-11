# Change

**Reload the page (or close and reopen the installed app).** Every account now has a unique username; registration asks for one, and existing accounts are given one automatically.

- `users.username` is unique and case-insensitive. New registrations need 3–24 letters, numbers, `_` or `-`; a duplicate returns 409 and the sign-up form shows the failure message.
- At startup, existing accounts are backfilled with a slug of their name (or email local part), adding a number when the slug is taken. Production's `Graham` becomes `graham` and `admin` stays `admin`.
- The sign-up panel has a **Username** field. The account bar shows `@username` beside the display name, and login, verification and `/auth/me` return the username.
- The manual tells new users to choose a unique username.
- 41 API tests pass; `asdoc-check` is clean. Checked locally: backfill, duplicate rejection, registration, email verification and the `@uniquecheck` handle.
