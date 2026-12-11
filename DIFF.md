# Change

**Reload the page (or close and reopen the installed app).** Inbox messages now have a **Reply** button.

- The inbox reader builds a fixed card once per message: sender display name and pin title, body, and **Reply**. Reply opens a dialog headed **Reply** with "Reply to <display name>", a box, **Send** and **Cancel**.
- `POST /messages/{id}/reply` finds a message the signed-in reader received and sends the reply to that message's sender on the same pin, with no email. The original is marked read.
- `GET /messages` now includes the sender's display name for the reply heading. Users are still identified only by display name.
- 48 API tests pass; `asdoc-check` is clean. Local end-to-end: owner opened the inbox, replied, the sender saw the reply unread with the owner's display name, and the reply body. No production test login was available for the signed-in live check.
