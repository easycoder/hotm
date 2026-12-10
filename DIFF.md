# Change

**Deploy and reload. The banner has a language selector, and the duplicated account control is gone.**

- The banner shows EN/FR/DE/IT/ES/PT. Changing it stores `hotm.lang` and reloads; all fixed UI text comes from `ui/strings.json` (58 strings per language).
- The account area appeared twice because `$AccountBar` was defined at the layout root and referenced from inside the banner, so Webson rendered it at both places. It is now defined inside `$BannerItems`; there is one bar and one button.
- New pins record `pins.lang` from the selected language; existing pins keep the default `en`.
- `ui/sw.js` is `hotm-shell-v5` and caches `strings.json`.
- Tests: 26 pass. The browser check covered EN/FR/DE, the signed-in bar and a pin created in French.
- The translations are a first pass and need native review; pin content and the country pins' fact labels are not translated yet.
