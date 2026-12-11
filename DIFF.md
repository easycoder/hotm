# Change

**Reload the page (or close and reopen the installed app).** The sign-in password field now has an eye button that shows or hides what you have typed.

- The button sits at the end of the password input. It starts hidden (`type="password"`); tapping the eye switches to text and changes the symbol to the hiding face; tapping again hides it. The button has a translated accessible label.
- The field returns to hidden whenever the sign-in dialog opens or changes mode, so a password is not left visible.
- 49 API tests pass (no API change); `asdoc-check` is clean. Local check: the eye showed the typed password, hid it again, and sign-in still worked with the field in either state.
