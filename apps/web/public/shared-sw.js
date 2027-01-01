/* global self, caches, fetch, Response */
const SHELL = "/shared-offline.html";

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open("tripmind-shared-shell");
    await cache.add(SHELL);
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.mode !== "navigate" || url.origin !== self.location.origin || !/^\/(shared|trips)\/[^/]+\/?$/.test(url.pathname)) return;
  // Cache only the public static shell; never cache a response keyed by the share or trip URL.
  event.respondWith(fetch(request, { cache: "no-store" }).catch(async () =>
    await caches.match(SHELL) || Response.error()
  ));
});
