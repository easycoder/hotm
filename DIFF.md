# Change

**Reload the page (or close and reopen the installed app).** Conversation messages now show when they were sent, and a sent message changes **Cancel** to **Close**.

- Each thread message carries a `timestamp` (Unix milliseconds); the reader formats it on the device as `YYYY-MM-DD HH:MM` in small text beside the sender name.
- Opening the pin-message or reply dialog resets the secondary button to **Cancel**; after a successful send it reads **Close**. A failed send leaves **Cancel**.
- 48 API tests pass; `asdoc-check` is clean. Local check: four timestamps rendered in small type, reply and pin-message buttons changed from Cancel to Close after sending.
