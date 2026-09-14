// Service worker minimo: solo lo necesario para que el navegador ofrezca
// "instalar app" (PWA). No cachea /api/* a proposito (los pendientes/estado
// tienen que ser siempre datos en vivo, nunca una respuesta vieja guardada).
const CACHE = "mdy-panel-v1";
const ARCHIVOS_ESTATICOS = [
  "/", "/index.html", "/styles.css", "/app.js", "/manifest.json",
  "/icons/icon-192.png", "/icons/icon-512.png",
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
    caches.match(evt.request).then((cached) => cached || fetch(evt.request))
  );
});
