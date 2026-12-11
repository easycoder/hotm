# Change

**Reload the page (or close and reopen the installed app).** The **Account** dialog keeps its **Close** button pinned while the details scroll.

- The panel is now a flex column capped at `90dvh`: the title and three sections scroll in the body, and **Close** sits in a footer that stays visible.
- Checked at 900×1000 and 390×844: the button stays inside the viewport and does not move when the body scrolls to the end.
- No API or AllSpeak change. 46 API tests pass and `asdoc-check` is clean.
