/* ЭлектроЗаказ 1.0.9 — shell cache only. API always needs network. */
const CACHE = "elektrozakaz-shell-v1.0.9-fix1";
const SHELL = ["/", "/static/css/app.css", "/static/js/app.js", "/static/icons/icon.svg", "/manifest.webmanifest"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())
  );
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws")) return; // network only
  if (e.request.method !== "GET") return;
  e.respondWith(
    caches.match(e.request).then((cached) => cached || fetch(e.request).then((r) => {
      const copy = r.clone();
      if (r.ok && (url.pathname.startsWith("/static/") || url.pathname === "/")) {
        caches.open(CACHE).then((c) => c.put(e.request, copy));
      }
      return r;
    }).catch(() => cached))
  );
});
