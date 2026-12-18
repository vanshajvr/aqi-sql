// Service worker: makes the site installable and lets it open offline.
// Served from /sw.js (api/main.py) so it controls the whole site, not just /static/.
//
// Strategy, chosen so a new deploy is never hidden behind a stale cache:
//   our own CSS/JS                      : cache first. Their URLs carry a version, so
//     a saved page gets the files it was built with, never a mix of two versions
//   the page and /api/*                 : network first, cache as fallback
//     (offline, the board shows the last readings it saw, with their times).
//     Pages also fall back after PAGE_WAIT_MS, so a returning visitor
//     sees the site at once while Render's free server wakes up
//   third-party libraries and fonts     : cache first (versioned URLs)
//   map tiles                           : not cached (too many, change often)
const CACHE = "delhi-air-v7";
const PAGE_WAIT_MS = 2000;            // an awake server answers in under a second
const SHELL = ["/", "/now", "/static/icons/icon-192.png", "/manifest.webmanifest"];
const CDN = ["cdn.plot.ly", "unpkg.com", "fonts.googleapis.com", "fonts.gstatic.com"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then(async (c) => {
    await c.addAll(SHELL);
    // ...and the scripts and styles those pages ask for, by version
    const html = await Promise.all(["/", "/now"].map(async (p) => (await c.match(p)).text()));
    await c.addAll([...new Set(html.join("").match(/\/static\/[\w-]+\.(?:js|css)\?v=\w+/g) || [])]);
  }).then(() => self.skipWaiting()));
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
  const keep = response.type === "opaque" || (response.ok && response.headers.get("Cache-Control") !== "no-store"
    && (new URL(request.url).origin !== self.location.origin || ours(request, response)));
  if (keep) cache.put(request, response.clone());
  return response;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.pathname.startsWith("/download/")) return;   // large file: straight to the network, never cached
  if (url.origin === self.location.origin && url.pathname.startsWith("/static/") && url.searchParams.has("v")) {
    event.respondWith(cacheFirst(request));
  } else if (url.origin === self.location.origin) {
    event.respondWith(networkFirst(event, url.pathname.startsWith("/api/") ? 0 : PAGE_WAIT_MS));
  } else if (CDN.includes(url.hostname)) {
    event.respondWith(cacheFirst(request));
  }
  // anything else (map tiles, news links) goes straight to the network
});
