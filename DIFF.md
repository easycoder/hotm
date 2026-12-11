# Change

**Reload the page (or close and reopen the installed app).** A signed-in reader now has an **Account** dialog for changing their username, password and email address.

- **Account** sits beside **Log out** in the banner. It opens a panel with three sections: username and **Save username**; current email, new address, current password and **Send confirmation**; current password, new password, confirmation and **Save password**.
- A username change is immediate and still case-insensitively unique.
- A password change needs the current password, at least 8 characters, and a matching confirmation.
- An email change needs the current password. A 24-hour confirmation link goes to the new address, and the old address keeps working until it is opened. The old address is sent a notice after the change; a taken address is refused.
- New endpoints: `POST /auth/username`, `/auth/password`, `/auth/email` and `/auth/email/confirm`. A new `email_changes` table stores only token hashes.
- The manual and `README` describe the dialog. 45 API tests pass; `asdoc-check` is clean. Locally checked: all three changes, wrong-password and mismatch feedback, the email link, the old-address notice, and logging in with the new email and password.
