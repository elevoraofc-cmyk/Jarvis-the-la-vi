// JARVIS no celular — service worker: abre offline e cuida do aviso fixo.
const CACHE = "jarvis-app-v10";
const SHELL = ["./", "./index.html", "./manifest.webmanifest",
               "./icon-192.png", "./icon-512.png", "./icon-maskable.png", "./apple-touch-icon.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Só os arquivos do próprio app passam por aqui. Gemini e Supabase vão direto
// para a rede, sempre.
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin) return;
  // Rede primeiro (pega atualizações), cache quando estiver sem internet.
  e.respondWith(
    fetch(e.request)
      .then((r) => {
        const copia = r.clone();
        caches.open(CACHE).then((c) => c.put(e.request, copia)).catch(() => {});
        return r;
      })
      .catch(() => caches.match(e.request, { ignoreSearch: true })
        .then((r) => r || caches.match("./index.html")))
  );
});

// Tocar no aviso fixo volta para o JARVIS.
self.addEventListener("notificationclick", (e) => {
  const falar = e.action === "falar";
  e.notification.close();
  e.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(async (cs) => {
      let client = cs.find((c) => "focus" in c);
      if (client) {
        await client.focus();
        if (falar) client.postMessage({ tipo: "jarvis-falar" });
        return;
      }
      client = await self.clients.openWindow("./");
      if (falar && client) client.postMessage({ tipo: "jarvis-falar" });
    })
  );
});
