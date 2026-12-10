# Change

**Deploy the API and UI, then reload the page.** On its first start the API converts every existing story into the editor's rows; the new editor and image uploads need the new endpoint.

- The story editor is now a concertina: one row open at a time, with **Add row**, **Up**, **Down** and **Delete row**. Styles are Heading 1–3, Text, Image full width, Image left with text right, Image right with text left, and centred Image. Images get an upload button, a description and a width of 25–100%.
- The filter bar now shows only the 20 most-used tags and wraps onto more lines on a phone. The editor offers the same 20 as tappable chips, with the text field still accepting a new tag and a five-tag save check.
- Opening a pin now hides the map, divider and filter bar on both desktop and phone, so the story gets the whole panel. The footer below the scrolling story carries **Close**, plus **Edit** and **Delete** when the pin is yours; the editor's footer carries **Save** and **Cancel** in the same place. Closing restores the map and filters.
- Uploads are resized to 1600 px and re-encoded in the browser, so EXIF/GPS do not travel. `POST /media` stores them under `HOTM_MEDIA_DIR/uploads/`; the API must be restarted to pick up `python-multipart`.
- Links work as Markdown: `[words](https://example.com)`, and `[the mill](pin:42)` opens that pin on the same page. The editor shows the syntax beside each text box.
- Save checks the title, the tags, and that no upload is still running; the API also refuses an image with an invalid address and more than 60 rows.
- Existing archive stories were poured into rows at startup: blank-line paragraphs became text rows, headings became heading rows, and standalone photographs became full-width image rows. The original rows remain readable if you restore an older database.
- The Tags field is unchanged. The two open questions from the tag pass (tag picker, tag merge) are still open.
- The API now fills empty strings instead of null in `rows`, and the editor also treats old null/undefined values as empty; image rows no longer show `null` where their side text should be.
- The editor keeps its own copy of the pin it opened, so a background map scan can no longer replace the story with a pin summary while the editor is loading.
- `strings.json` is network-first and the service-worker shell is at `v9`. The script refetches the strings if the new editor labels are missing, so an old cache cannot turn row labels into `undefined`.
- Live API responses now carry `Cache-Control: no-store`, so reopening a pin reads the story just saved rather than a cached copy.
- The UI deploy now sets `D755`/`F644`; `js/upload.js` had been uploaded as mode 600 and Apache answered 403. `./deploy/deploy-ui.sh` fixes it.
- A new full-screen user guide at `ui/manual.html` explains the map, pins, stories, pictures, tags, privacy and safety in short, friendly English. **How to use this map**, under the map, opens it in the same tab. The guide has a large, always-visible **Back to the map** button at the top (and another at the end).
- Internal links other than pin links now navigate normally; the document-level link handler had been swallowing the new Help link. The service-worker shell is at `v12` and caches the guide for offline use.
- A full-screen splash opens the app: the archive's young-woman-over-the-gorge image, the title **Here On The Map**, and the line **Every place has a story.** It stays for five seconds, can be dismissed by tap or key, and now shows on every page load (the once-per-session rule was why it could fail to appear on a phone). The image is a placeholder from the 2019 archive until commissioned art replaces it.
- Tests: 35 pass. `asdoc-check` reports no errors or warnings.
