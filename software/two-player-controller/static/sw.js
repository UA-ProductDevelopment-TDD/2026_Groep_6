// Service worker for the Bittle Duo app.
// The game needs the laptop anyway, so it always fetches fresh from the network.
// Only when the laptop can't be reached does it show the last saved page,
// which then keeps retrying the connection by itself.
const CACHE = 'kameleon-go-v46';
const SHELL = ['/horizontal', '/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png'];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET' || new URL(req.url).pathname === '/ws') return;
  event.respondWith(
    fetch(req, { cache: 'no-cache' })      // always ask the laptop, never use an old copy from the browser
      .then(res => {
        const copy = res.clone();
        caches.open(CACHE).then(cache => cache.put(req, copy));
        return res;
      })
      .catch(() => caches.match(req))
  );
});
