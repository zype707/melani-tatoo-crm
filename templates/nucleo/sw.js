/* Service worker: solo cachea recursos estáticos y una página sin conexión.
   Nunca guarda páginas con datos de clientes. */
const CACHE = "estudio-{{ version }}";
const RECURSOS = [{% for r in recursos %}"{{ r }}", {% endfor %}"/offline/"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(RECURSOS)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((claves) => Promise.all(claves.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).catch(() => caches.match("/offline/")));
    return;
  }
  if (url.pathname.startsWith("/static/")) {
    e.respondWith(caches.match(req).then((r) => r || fetch(req).then((resp) => {
      const copia = resp.clone();
      if (resp.ok) caches.open(CACHE).then((c) => c.put(req, copia));
      return resp;
    })));
  }
});

/* Notificaciones push (Web Push). El servidor envía {titulo, cuerpo, url, etiqueta, ts} cifrado:
   el servicio push del navegador no puede leerlo. */
const ICONO = "{{ icono|escapejs }}";

self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = { cuerpo: e.data ? e.data.text() : "" }; }
  const opciones = {
    body: d.cuerpo || "",
    icon: ICONO,
    data: { url: d.url || "/" },
    timestamp: d.ts || Date.now(),
  };
  if (d.etiqueta) { opciones.tag = d.etiqueta; opciones.renotify = true; }
  e.waitUntil(self.registration.showNotification(d.titulo || "{{ ajustes.nombre|escapejs }}", opciones));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const destino = new URL((e.notification.data && e.notification.data.url) || "/", self.location.origin);
  if (destino.origin !== self.location.origin) return;  // solo se abren páginas de la propia app
  e.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((ventanas) => {
      const abierta = ventanas.find((v) => v.url.startsWith(self.location.origin) && "focus" in v);
      if (abierta) {
        return abierta.focus().then((v) => (v && "navigate" in v ? v.navigate(destino.href) : null)).catch(() => self.clients.openWindow(destino.href));
      }
      return self.clients.openWindow(destino.href);
    })
  );
});
