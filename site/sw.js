/* Service worker de Atlas.
 *  - La interfaz se guarda en caché al instalar y funciona sin conexión.
 *  - Los datos (data/*.json) se piden primero a la red y, si falla, se sirve la última copia.
 *  - __BUILD__ lo sustituye el flujo de despliegue por el SHA del commit: cada despliegue renueva la caché.
 */
const BUILD = "__BUILD__";
const DEV = BUILD.startsWith("__");
const SHELL = `atlas-shell-${BUILD}`;
const DATA = "atlas-data-v1";
const FILES = [
  "./", "index.html", "manifest.webmanifest", "css/app.css", "icons/icon.svg",
  "js/theme-init.js", "js/app.js", "js/filters.js", "js/store.js", "js/ui.js", "js/map.js", "js/lean.js", "js/translate.js", "js/i18n.js",
  "js/lang/es.js", "js/lang/en.js", "js/lang/fr.js", "js/lang/de.js", "js/lang/pt.js", "js/lang/it.js",
  "js/views/common.js", "js/views/home.js", "js/views/scope.js", "js/views/conflicts.js", "js/views/misc.js",
];

self.addEventListener("install", (e) => {
  e.waitUntil((async () => {
    if (!DEV) await (await caches.open(SHELL)).addAll(FILES);
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k !== SHELL && k !== DATA) await caches.delete(k);
    await self.clients.claim();
  })());
});

async function networkFirst(req, cacheName, timeoutMs = 8000) {
  const cache = await caches.open(cacheName);
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetch(req, { signal: ctl.signal, cache: "no-cache" });
    if (res.ok) cache.put(req, res.clone());
    return res;
  } catch {
    const hit = await cache.match(req);
    if (hit) return hit;
    throw new Error("offline");
  } finally { clearTimeout(timer); }
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;               // imágenes y enlaces externos: que los gestione el navegador
  if (url.pathname.includes("/data/")) { e.respondWith(networkFirst(req, DATA)); return; }
  if (DEV) return;
  e.respondWith((async () => {
    const hit = await caches.match(req, { ignoreSearch: true });
    if (hit) return hit;
    try { return await fetch(req); } catch {
      if (req.mode === "navigate") { const idx = await caches.match("index.html"); if (idx) return idx; }
      throw new Error("offline");
    }
  })());
});
