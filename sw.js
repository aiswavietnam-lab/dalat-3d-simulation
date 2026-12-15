const CACHE_NAME = 'dalat-3d-assets-v28';
const MAX_ENTRIES = 400;

self.addEventListener('install', event => {
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))
    ).then(() => self.clients.claim()).catch(() => {})
  );
});

function isCacheableAsset(url) {
  if (url.origin !== self.location.origin) return false;
  const p = url.pathname;
  if (!p.includes('/assets/')) return false;
  if (p.endsWith('_manifest.json')) return false;
  return /\.(glb|jpg|jpeg|png|webp|json)$/i.test(p);
}

async function trimCache(cache) {
  try {
    const keys = await cache.keys();
    const excess = keys.length - MAX_ENTRIES;
    for (let i = 0; i < excess; i++) {
      await cache.delete(keys[i]);
    }
  } catch (_) {}
}

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (!isCacheableAsset(url)) return;

  event.respondWith((async () => {
    try {
      const cache = await caches.open(CACHE_NAME);
      const cached = await cache.match(req);
      if (cached) return cached;
      const res = await fetch(req);
      if (res && res.ok && res.status === 200) {
        try {
          await cache.put(req, res.clone());
          await trimCache(cache);
        } catch (_) {}
      }
      return res;
    } catch (_) {
      return fetch(req);
    }
  })());
});
