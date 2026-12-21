// Minimaler Service Worker: macht die App installierbar und hält Optik, Schriften und Icons im Cache.
// Seiten kommen immer frisch vom Server, damit der Bestand stimmt.
// __VERSION__ ersetzt der Server durch die Prüfsumme der statischen Dateien.
const CACHE = "weinkeller-__VERSION__";
const ASSETS = ["style.css", "app.js", "icons.svg"].map((f) => `/static/${f}?v=__VERSION__`);

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(ASSETS)));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) =>
    Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || !url.pathname.startsWith("/static/")) return;
  e.respondWith(caches.open(CACHE).then(async (cache) => {
    const hit = await cache.match(e.request);
    if (hit) return hit;
    const res = await fetch(e.request);
    if (res.ok) cache.put(e.request, res.clone());
    return res;
  }));
});
