/* Here On The Map service worker.
 *
 * The shell is cached so an installed app opens without a network. Pins and
 * photographs are not cached: they are live data from the API, and a stale
 * pin is worse than an empty one. The AllSpeak runtime is loaded from
 * allspeak.ai and is left to the browser's HTTP cache.
 *
 * Bump CACHE when the shell changes so old copies are discarded.
 */
const CACHE = 'hotm-shell-v61';
const RUNTIME_CACHE = 'hotm-runtime-v1';
const RUNTIME_URL = 'https://allspeak.ai/dist/allspeak.js';

const SHELL = [
  './',
  './index.html',
  './manual.html',
  './reference.html',
  './search.html',
  './search.css',
  './docs.css',
  './splash-2026.jpg',
  './hotm.json',
  './hotm-main.allspeak',
  './hotm-account.allspeak',
  './hotm-viewer.allspeak',
  './hotm-reports.allspeak',
  './hotm-editor.allspeak',
  './hotm-messages.allspeak',
  './hotm-report-form.allspeak',
  './hotm-filters.allspeak',
  './hotm-session.allspeak',
  './strings.json',
  './config.json',
  './manifest.webmanifest',
  './js/osm.js',
  './js/upload.js',
  './js/locate.js',
  './vendor/leaflet/leaflet.css',
  './vendor/leaflet/leaflet.js',
  './vendor/leaflet/images/layers.png',
  './vendor/leaflet/images/layers-2x.png',
  './vendor/leaflet/images/marker-icon.png',
  './vendor/leaflet/images/marker-icon-2x.png',
  './vendor/leaflet/images/marker-shadow.png',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/icon-maskable-512.png',
  './icons/apple-touch-icon.png',
  './icons/favicon-32.png'
];

const NETWORK_FIRST = [/\/$/, /\/index\.html$/, /\/manual\.html$/, /\/reference\.html$/, /\/search\.html$/, /\/docs\.css$/, /\/search\.css$/, /\/config\.json$/, /\/strings\.json$/, /\.allspeak$/, /\/js\/locate\.js$/, /\/js\/osm\.js$/, /\/hotm\.json$/, /\/splash[^/]*\.jpg$/];

self.addEventListener('install', event => {
  event.waitUntil(
    Promise.all([
      caches.open(CACHE).then(cache => cache.addAll(SHELL)),
      // The runtime is cross-origin but sends CORS headers. Cache it under a
      // canonical URL so the page's cache-busting query does not defeat the
      // offline copy.
      caches.open(RUNTIME_CACHE).then(cache => cache.add(RUNTIME_URL)).catch(() => {})
    ]).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(
        keys.filter(key => key !== CACHE && key !== RUNTIME_CACHE).map(key => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') {
    return;
  }

  const url = new URL(request.url);

  if (url.origin === 'https://allspeak.ai' && url.pathname === '/dist/allspeak.js') {
    event.respondWith(
      caches.open(RUNTIME_CACHE).then(cache =>
        cache.match(RUNTIME_URL).then(cached => {
          const network = fetch(request)
            .then(response => {
              if (response && response.status === 200) {
                cache.put(RUNTIME_URL, response.clone());
              }
              return response;
            })
            .catch(() => cached);
          return cached || network;
        })
      )
    );
    return;
  }

  if (url.origin !== self.location.origin) {
    return;
  }

  const path = url.pathname;
  const networkFirst = NETWORK_FIRST.some(pattern => pattern.test(path));

  if (request.mode === 'navigate' || networkFirst) {
    event.respondWith(
      fetch(request)
        .then(response => {
          if (response && response.status === 200) {
            const copy = response.clone();
            caches.open(CACHE).then(cache => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => caches.match(request).then(cached => cached || caches.match('./index.html')))
    );
    return;
  }

  event.respondWith(
    caches.match(request).then(cached => {
      const network = fetch(request)
        .then(response => {
          if (response && response.status === 200) {
            const copy = response.clone();
            caches.open(CACHE).then(cache => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => cached);
      return cached || network;
    })
  );
});
