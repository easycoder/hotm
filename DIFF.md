# Change

**Reload the search page** (or hard-refresh). **Use my location**, under Near a point, now fills the latitude and longitude from the browser and offers a 2 km radius when the radius field is empty.

- `ui/js/locate.js` adds the AllSpeak command `locate me giving Latitude and Longitude` with an `on failure` clause. `search.html` loads it before starting AllSpeak; a refusal or a browser without geolocation shows the reason.
- The button only preloads; it does not run the search, so the radius can be adjusted first. Existing saved searches still restore normally.
- The service worker is now `hotm-shell-v21` and includes the location plugin. No API change.
- 68 API tests still pass. Tested with a stubbed position (headless Chrome denies the real permission): the fields filled, the 2 km radius appeared, and Search returned the expected nearby result.
