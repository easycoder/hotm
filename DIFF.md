# Change

**Reload the page (or close and reopen the installed app).** Each viewed pin now shows its ID under the title, with a **Copy** button.

- The line reads e.g. **Pin #63**. **Copy** puts just the numeric ID on the clipboard and changes to **Copied**; closing the pin hides the line.
- The heading and button labels are translated. No API change.
- 49 API tests pass; `asdoc-check` is clean. Local check: the line appeared for pin 63, **Copy** put `63` on the clipboard, and it hid on Close.
