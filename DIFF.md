# Change

**Restart the API and reload the map.** Photograph uploads are now a site-editor feature only and capped at 50 per account; the API is URL-only.

- `POST /media` is hidden from OpenAPI and returns 403 unless the request comes from the map page's origin. API clients must put an image URL in an image row.
- The site editor still resizes and uploads, but the server stops at 50 files per account (`HOTM_UPLOAD_PHOTO_LIMIT`) within the existing 20 MB allowance. `/auth/usage` returns `photo_limit`, and the Account dialog shows "N of 50 photos".
- The manual explains the cap and the free image-link route; the reference says the API takes URLs only and records the site-only upload route.
- Fixed the nginx `/media` redirect that turned the editor's upload POST into a GET. `/media` now has its own exact location beside `/media/`.

60 API tests pass. Deployed API and UI; production has no uploaded media at present, so nobody is retroactively over the cap.
