/* OPSAT service worker: caches the app shell only. Never touches /api/, /term/
   or /sounds/ (live data, terminal, user files). Behind an auth proxy, redirected or
   non-OK responses are never cached, so an expired login is never frozen in. */
const VERSION = "opsat-shell-v18";
const SHELL = [
  "/", "/index.html", "/manifest.webmanifest",
  "/css/opsat.css", "/css/opsat-v2.css", "/css/opsat-contrast.css", "/css/opsat-v6.css",
  "/js/md.js", "/js/opsat.js", "/js/werkzeuge.js", "/js/graph.js", "/js/ui.js", "/js/views.js", "/js/flipper.js",
  "/assets/mark.svg", "/assets/icons/icon-192.png", "/assets/icons/icon-512.png",
];
const BYPASS = /^\/(api|term|sounds)(\/|$)/;
const cacheable = (res) => res && res.ok && res.type === "basic" && !res.redirected;

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(VERSION);
    await Promise.all(SHELL.map(async (url) => {
      try {
        const res = await fetch(url, { cache: "no-cache", credentials: "same-origin", redirect: "manual" });
        if (cacheable(res)) await cache.put(url, res);
      } catch { /* offline or login redirect: skip */ }
    }));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const k of await caches.keys()) if (k !== VERSION) await caches.delete(k);
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || BYPASS.test(url.pathname)) return;

  if (req.mode === "navigate") {
    // network first; the browser handles auth-proxy redirects itself
    event.respondWith((async () => {
      try {
        const res = await fetch(req);
        if (cacheable(res) && url.pathname === "/") (await caches.open(VERSION)).put("/", res.clone());
        return res;
      } catch {
        return (await caches.match("/")) || new Response("OPSAT offline", { status: 503, headers: { "Content-Type": "text/plain" } });
      }
    })());
    return;
  }

  if (/^\/(css|js|fonts|assets)\//.test(url.pathname) || url.pathname === "/manifest.webmanifest") {
    // network first (deploys show up at once), cache as offline fallback
    event.respondWith((async () => {
      const cache = await caches.open(VERSION);
      try {
        // revalidate with the server so old and new scripts never mix after a deploy
        const res = await fetch(req, { cache: "no-cache" });
        if (cacheable(res)) cache.put(req, res.clone());
        return res;
      } catch {
        return (await cache.match(req)) || new Response("", { status: 504 });
      }
    })());
  }
});
