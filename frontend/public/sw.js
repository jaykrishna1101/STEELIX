/* LokSuno Static Asset Service Worker
 * Strictly caches immutable build assets & public manifest/icons.
 * Uses network-first for navigation HTML and NEVER caches /api/, /auth/, Supabase, or Authorization requests.
 */
const STATIC_CACHE = 'loksuno-static-v2'
const STATIC_SHELL_FILES = ['/manifest.webmanifest']
const STATIC_EXT_RE = /\.(?:js|css|woff2?|ttf|png|jpg|jpeg|svg|webp|ico|webmanifest)$/i

self.addEventListener('install', (event) => {
  self.skipWaiting()
  event.waitUntil(
    caches.open(STATIC_CACHE).then((cache) => cache.addAll(STATIC_SHELL_FILES)).catch(() => undefined),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== STATIC_CACHE).map((k) => caches.delete(k))),
      )
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const { request } = event
  if (request.method !== 'GET') return

  const url = new URL(request.url)
  if (
    url.origin !== self.location.origin ||
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/auth/') ||
    url.hostname.includes('supabase.co') ||
    request.headers.has('Authorization')
  ) {
    return
  }

  // Network-first for HTML navigations so users never receive stale build manifests across deployments.
  const isNavigation =
    request.mode === 'navigate' ||
    (request.headers.get('accept') || '').includes('text/html')
  if (isNavigation) {
    event.respondWith(fetch(request).catch(() => caches.match('/index.html')))
    return
  }

  // Only cache explicit versioned static assets (/assets/ or static file extensions without query tokens).
  const isStaticAsset =
    url.pathname.startsWith('/assets/') ||
    (STATIC_EXT_RE.test(url.pathname) && !url.search)
  if (!isStaticAsset) {
    return
  }

  event.respondWith(
    caches.match(request).then(
      (cached) =>
        cached ||
        fetch(request).then((networkResponse) => {
          if (networkResponse && networkResponse.status === 200 && networkResponse.type === 'basic') {
            const copy = networkResponse.clone()
            void caches.open(STATIC_CACHE).then((cache) => cache.put(request, copy))
          }
          return networkResponse
        }),
    ),
  )
})
