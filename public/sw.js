// Service worker minimo: solo lo necesario para que el navegador ofrezca
// "instalar app" (PWA). No cachea /api/* a proposito (los pendientes/estado
// tienen que ser siempre datos en vivo, nunca una respuesta vieja guardada).
//
// Estrategia para el resto (html/css/js/iconos): red primero, cache solo
// como respaldo sin conexion. Con cache-first (version anterior de este
// archivo) un fix en styles.css/app.js quedaba invisible para cualquiera
// que ya hubiera abierto la app una vez, porque el navegador seguia
// sirviendo la copia vieja guardada localmente para siempre.
const CACHE = "mdy-panel-v5";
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

// ---------- Notificaciones push ----------
// El payload lo cifra el backend (api/_webpush.py, RFC 8291) y llega aca
// ya descifrado por el navegador; solo queda mostrarlo.
self.addEventListener("push", (evt) => {
  let datos = { title: "MDY Call Reminder", body: "Tenes una novedad." };
  try {
    if (evt.data) datos = Object.assign(datos, evt.data.json());
  } catch (_) {}
  evt.waitUntil(
    self.registration.showNotification(datos.title, {
      body: datos.body,
      icon: "/icons/icon-192.png",
      badge: "/icons/icon-192.png",
      data: { url: datos.url || "/" },
    })
  );
});

self.addEventListener("notificationclick", (evt) => {
  evt.notification.close();
  const url = (evt.notification.data && evt.notification.data.url) || "/";
  evt.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((lista) => {
      for (const cliente of lista) {
        if ("focus" in cliente) return cliente.focus();
      }
      if (self.clients.openWindow) return self.clients.openWindow(url);
    })
  );
});
