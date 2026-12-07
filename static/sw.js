// Minimal service worker: only registered over HTTPS (browsers require a
// secure context). It makes the panel installable; data is never cached.
const SHELL = "tvk-shell-v1";
self.addEventListener("install", e => e.waitUntil(
  caches.open(SHELL).then(c => c.addAll(["/", "/static/icon-192.png", "/fonts/DMSans.ttf"])).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(
  caches.keys().then(ks => Promise.all(ks.filter(k => k !== SHELL).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api/")) return;
  // network first, shell from cache when the Pi is unreachable
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok && (u.pathname === "/" || u.pathname.startsWith("/static/") || u.pathname.startsWith("/fonts/"))) {
      const copy = r.clone();
      caches.open(SHELL).then(c => c.put(e.request, copy));
    }
    return r;
  }).catch(() => caches.match(e.request)));
});
