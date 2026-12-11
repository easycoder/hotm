# Change

**Reload the page (or close and reopen the installed app).** Signed-in messages to the admin now arrive in the normal Messages inbox, and pins have a **Report** button. Admins get a **Reports** viewer.

- A signed-in contact message is stored as a normal conversation with the admin and emailed; the admin can reply in **Messages**. Anonymous contact messages are still emailed only, because there is no account to reply to.
- **Report** on someone else's pin asks for an explanation and sends it to the admin by email and to a new Reports table. Admins see **Reports** at the top, choose a date range, and can **Suspend pending**, **Uphold & suspend**, or **Dismiss**. The reporter always gets a standard internal message; the owner is messaged when the pin is suspended or restored.
- Suspension uses a separate `suspended` flag, not `private`. Suspended pins are hidden from the map, pin and tag reads, and the owner cannot undo the suspension by changing privacy, editing or deleting the pin. A dismissal restores the pin unless another active report keeps it suspended.
- 49 API tests pass; `asdoc-check` is clean. Local checks: report dialog sent, admin viewer showed and suspended the report, pin reads returned 404 while suspended, owner privacy toggle did not restore it, dismissal made it public, and the reporter received the internal messages. Live signed-in testing was not possible without a production test login.
