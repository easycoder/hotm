# Change

**Reload the page (or close and reopen the installed app).** Image rows can now use a direct image link instead of an upload, and **Account** shows image-storage use against a 20 MB free allowance.

- Every image row has an **Or use a direct image link** box and **Use link** button. The link must start with `http://` or `https://`; the picture stays at that address and stores no bytes. Existing sources are shown in the box.
- `GET /auth/usage` returns uploaded bytes, the allowance and photo count. The Account dialog shows e.g. **0.0 MB of 20 MB used (1 photo)** and says text and image links are free.
- `POST /media` refuses an upload that would take the account over `HOTM_FREE_IMAGE_BYTES` (default 20 MB) with a 413. Remote links are not counted.
- 48 API tests pass; `asdoc-check` is clean. Local checks: a link row saved and previewed, usage stayed at 0.0 MB; a small upload showed **1 photo**; the API test covers the 413 limit.
