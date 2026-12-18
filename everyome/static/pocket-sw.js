/* Everyome Pocket's service worker: keeps the app's own files on the phone so it opens with no network.
   Served as /sw.js by core/pocket.py. Files come from the phone's copy at once and are refreshed from the computer in
   the background when it can be reached, so the app is never kept waiting by a computer that's out of range.
   The lab book itself is in IndexedDB (pocket.js); the sync API (/api/sync/...) always goes to the network. */
"use strict";
const CACHE = "everyome-pocket-v2";
const CORE = ["/", "/pocket.js", "/app.js", "/notebook.js", "/tools.js", "/app.css", "/fonts/fonts.css", "/themes.json", "/favicon.svg",
  "/pocket.webmanifest", "/apple-touch-icon.png", "/pocket-icon-192.png", "/api/pocket/catalogue"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api/sync/")) return;
  e.respondWith(caches.open(CACHE).then(async c => {
    const key = u.pathname === "/index.html" ? "/" : e.request;
    const hit = await c.match(key);
    const fresh = fetch(e.request).then(r => { if (r.ok) c.put(key, r.clone()); return r; });
    if (hit) { e.waitUntil(fresh.catch(() => {})); return hit; }
    return fresh;
  }));
});
