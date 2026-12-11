# Change

**Reload the page (or close and reopen the installed app).** A message to the map's owner now shows who sent it, and a message to a pin is stored for the in-app inbox instead of being emailed.

- For a signed-in sender, `POST /messages` snapshots the user id, name and email with the message; the email shows `Sender: Name <email> (user #id)`. Anonymous senders are marked `Anonymous (not signed in)`.
- The contact panel tells a signed-in reader that their name and email address will be included.
- Pin messages (`pin_id`) are stored with the owner's address and `emailed = 0`; nothing is sent to that user by email. This is the hook for the in-app messaging pass next.
- `GET /admin/messages` returns the sender fields. The manual's help note now mentions the name and email.
- 39 API tests pass; `asdoc-check` is clean. The signed-in path was checked locally (user #1, name and email in the row and the mail log); live now has the new columns and an anonymous test message stored with empty sender fields.
