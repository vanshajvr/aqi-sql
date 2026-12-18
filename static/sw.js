// Service worker: makes the site installable and lets it open offline.
// Served from /sw.js (api/main.py) so it controls the whole site, not just /static/.
//
// Strategy, chosen so a new deploy is never hidden behind a stale cache:
//   the page, our own CSS/JS and /api/* : network first, cache as fallback
//     (offline, the board shows the last readings it saw, with their times).
//     Pages and CSS/JS also fall back after PAGE_WAIT_MS, so a returning visitor
//     sees the site at once while Render's free server wakes up
//   third-party libraries and fonts     : cache first (versioned URLs)
//   map tiles                           : not cached (too many, change often)
const CACHE = "delhi-air-v5";
const PAGE_WAIT_MS = 2000;            // an awake server answers in under a second
const SHELL = ["/", "/now", "/static/map.js", "/static/pwa.js", "/static/style.css", "/static/site.css", "/static/site.js", "/static/theme.js", "/static/live.js", "/static/near_you.js", "/static/gl_base.js",
               "/static/icons/icon-192.png", "/manifest.webmanifest"];
const CDN = ["cdn.plot.ly", "unpkg.com", "fonts.googleapis.com", "fonts.gstatic.com"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Our pages carry X-Page (api/main.py). Render's own "waking up" screen doesn't,
// so it's never cached, and never shown to someone who has the page saved. Nor may
// it stand in for a script or stylesheet, which are never HTML.
const ours = (request, response) => response.ok && (request.mode === "navigate"
  ? response.headers.has("X-Page") : !(response.headers.get("Content-Type") || "").includes("text/html"));
let slowUntil = 0;      // after one timeout, that page's other files don't each wait too

async function networkFirst(event, waitMs) {
  const { request } = event;
  const cache = await caches.open(CACHE);
  const saved = () => cache.match(request, { ignoreSearch: request.mode === "navigate" });
  const network = fetch(request).then((response) => {
    if (ours(request, response)) event.waitUntil(cache.put(request, response.clone()));
    return response;
  });
  event.waitUntil(network.catch(() => {}));            // let a slow answer still refresh the cache
  try {
    const response = await (waitMs
      ? Promise.race([network, new Promise((r) => setTimeout(r, Date.now() < slowUntil ? 50 : waitMs, null))]) : network);
    if (!response) slowUntil = Date.now() + 10000;
    // The API's errors are passed on: an old answer in their place would look current
    if (response && (!waitMs || ours(request, response))) return response;
    return (await saved()) || (await network);
  } catch (err) {
    const cached = await saved();
    if (cached) return cached;
    if (request.mode === "navigate") return cache.match("/");
    throw err;
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(CACHE);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok || response.type === "opaque") cache.put(request, response.clone());
  return response;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.pathname.startsWith("/download/")) return;   // large file: straight to the network, never cached
  if (url.origin === self.location.origin) {
    event.respondWith(networkFirst(event, url.pathname.startsWith("/api/") ? 0 : PAGE_WAIT_MS));
  } else if (CDN.includes(url.hostname)) {
    event.respondWith(cacheFirst(request));
  }
  // anything else (map tiles, news links) goes straight to the network
});
