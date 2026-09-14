// Service worker minimo: solo lo necesario para que el navegador ofrezca
// "instalar app" (PWA). No cachea /api/* a proposito (los pendientes/estado
// tienen que ser siempre datos en vivo, nunca una respuesta vieja guardada).
//
// Estrategia para el resto (html/css/js/iconos): red primero, cache solo
// como respaldo sin conexion. Con cache-first (version anterior de este
// archivo) un fix en styles.css/app.js quedaba invisible para cualquiera
// que ya hubiera abierto la app una vez, porque el navegador seguia
// sirviendo la copia vieja guardada localmente para siempre.
const CACHE = "mdy-panel-v4";
const ARCHIVOS_ESTATICOS = [
  "/", "/index.html", "/styles.css", "/app.js", "/manifest.json",
  "/icons/icon-192.png", "/icons/icon-512.png", "/icons/favicon-32.png",
];

self.addEventListener("install", (evt) => {
  evt.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(ARCHIVOS_ESTATICOS)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", (evt) => {
  evt.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (evt) => {
  const url = new URL(evt.request.url);
  if (url.pathname.startsWith("/api/")) return; // siempre red, nunca cache
  evt.respondWith(
    fetch(evt.request)
      .then((resp) => {
        const copia = resp.clone();
        caches.open(CACHE).then((cache) => cache.put(evt.request, copia)).catch(() => {});
        return resp;
      })
      .catch(() => caches.match(evt.request))
  );
});
