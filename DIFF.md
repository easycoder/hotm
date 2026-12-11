# Change

**Reload the page (or close and reopen the installed app).** Pins now have a **Message** button, and signed-in readers have an in-app **Messages** inbox.

- In a pin viewer, someone else's pin shows **Message** in the footer. It opens a dialog naming the pin owner's display name, with a text box, **Send** and **Cancel**. Signed-out visitors are invited to **Create an account**; the button waits for a signed-in reader.
- `POST /messages` with `pin_id` now requires sign-in, refuses your own pin, and stores the message for the pin owner in `messages.to_user_id`. It is never emailed, and only the sender's display name is kept for the recipient.
- `GET /messages` returns the signed-in reader's inbox with an unread count; `POST /messages/read` marks it read. The admin contact inbox only shows contact-form rows.
- A **Messages** button in the banner shows the unread count and opens a reader with sender display name, pin title and message body. Opening it marks the messages read.
- The manual explains messaging, the registration invitation and the Messages count. 48 API tests pass; `asdoc-check` is clean. Local end-to-end checked: send from one account, unread count on the other, reader, mark read, own-pin button hidden, and the signed-out registration invitation.
