# Change

**Reload the page (or close or reopen the installed app).** Administrators can now see every pin and edit, move or delete any of them.

- Admin map, pin and tag reads include private and suspended pins. The viewer returns `can_edit: true`, so Edit, Move and Delete appear on other people's pins, including suspended ones, with an admin-specific suspension warning.
- The API lets an admin update or delete any pin; deleting still closes open/pending reports and messages their reporters, now saying an administrator deleted the pin when that is the case.
- 51 API tests pass; `asdoc-check` is clean. Local admin UI check: a suspended pin owned by someone else appeared orange, showed the admin warning, and Edit/Move/Delete were available.
