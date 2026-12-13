# Rename the pin origin field

**Action:** back up the live database, deploy the API and restart it so the migration runs. The UI can stay as-is; it ignores the new field.

- The read-only `pins.api` boolean is replaced by `pins.origin`, a text field with current values `ui` and `api`. Text leaves room for future origins.
- All existing pins default to `ui`; a pin created through `POST /v1/pins` with a token gets `api`; a site-created pin gets `ui`.
- The migration also converts any development database that already has the short-lived `api` boolean, then removes that column when SQLite allows it.
- The create body does not accept `origin`; sending it returns 422. The field is returned by pin summaries, details and public details.
- Verified on a copy of the live backup: 309 pins, all `ui`. Pre-migration backup: `/srv/hotm/backups/hotm-20261213T173814Z-before-api.db`.
- 91 API tests pass.
