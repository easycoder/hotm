# Feature requests

AllSpeak runtime or vocabulary the project needed and had to work around. The
authoritative list for language changes lives in the AllSpeak repository; this
file is the project-side record.

## 2026-12-09 — Browser REST has GET and POST only

- **Area:** browser runtime, `rest` domain.
- **Request:** `rest put`, `rest patch` and `rest delete` (the curriculum
  describes all four verbs; the JS runtime's `REST.js` implements only GET and
  POST).
- **Workaround:** the API keeps proper `PATCH`/`DELETE` routes and adds
  `POST /pins/{id}/update` and `POST /pins/{id}/delete` aliases for the UI. The
  UI never needs a verb the runtime lacks.
- **Status:** open.

## 2026-12-09 — Pointer drag for the map/story divider

- **Area:** browser runtime, pointer/touch events.
- **Request:** a pointer-drag event carrying the pointer's client coordinates,
  so the divider between the map and the story panel can be dragged on a phone.
  `on drag` is HTML5 drag-and-drop, not touch/pointer movement.
- **Workaround:** the layout is a fixed 45% map / 55% story split for now.
- **Status:** open.
