# Change

**Reload the page (or close and reopen the installed app).** Messages are now conversations: the inbox lists one card per thread, and opening it shows the chain.

- `messages` gained `thread_id`; new pin messages start a thread and every reply stays in it. Existing user messages were given their own thread on migration.
- `GET /messages` returns threads with the other display name, pin title, latest preview, the newest four messages, `total`, `has_more` and unread count. `GET /messages/threads/{id}` returns the full chain; opening a thread marks only that thread read.
- The reader lists conversations. **View** opens the chain with the newest four; **Show all** fetches the rest. **Reply** answers the other participant and refreshes the chain after sending.
- The Messages button counts all unread messages, including replies, and only drops the threads you have opened.
- 48 API tests pass; `asdoc-check` is clean. Local checks: a six-message chain showed four then all six; a reply refreshed to seven; the sender saw **Messages (2)** for unread replies and it cleared after opening the thread. Live signed-in flow was not exercised because there is no production test login.
