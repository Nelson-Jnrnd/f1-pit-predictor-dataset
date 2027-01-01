// The page opens even without network, and then says so. Race data is never kept here.
const SHELL = ['./', 'app.js', 'draw.js', 'field.js', 'tele.js', 'alerts.js', 'app.css', 'titillium-400.woff2', 'titillium-600.woff2', 'titillium-700.woff2'];
self.addEventListener('install', e => e.waitUntil(caches.open('shell').then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  const path = new URL(e.request.url).pathname, base = new URL('./', self.location).pathname;
  const name = path === base ? './' : path.slice(base.length);
  if (e.request.method !== 'GET' || !SHELL.includes(name)) return;
  // The server first, so that a new version shows at once. A slow network gets the copy after 3 seconds.
  e.respondWith((async () => {
    const cache = await caches.open('shell'), copy = await cache.match(name);
    const fresh = fetch(e.request).then(r => { if (r.ok) cache.put(name, r.clone()); return r.ok || !copy ? r : copy; }); // a host answers with its own page while the server restarts
    if (!copy) return fresh;
    fresh.catch(() => {});
    return Promise.race([fresh, new Promise(done => setTimeout(done, 3000, copy.clone()))]).catch(() => copy);
  })());
});
