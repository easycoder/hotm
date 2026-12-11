# Change

**Reload the page (or close and reopen the installed app).** Opening the Messages reader now clears the unread count on the button.

- `OpenInbox` marks all of the signed-in reader's unread messages read after refreshing the thread list, then sets the button back to plain **Messages**.
- Opening a conversation still marks that thread read; the count has already cleared at the list.
- 48 API tests pass; `asdoc-check` is clean. Local check: **Messages (1)** became **Messages** as soon as the reader opened, with the thread cards still shown.
