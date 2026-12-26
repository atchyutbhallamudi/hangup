// Runs in the background on the guardian's phone, so alerts arrive when the page is closed.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  const { title, body } = event.data.json();
  event.waitUntil(
    self.registration.showNotification(title, {
      body,
      icon: "icon-192.png",
      tag: "call", // a red alert replaces the yellow one
      renotify: true,
      requireInteraction: true,
      vibrate: [500, 200, 500, 200, 500],
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const open = async () => {
    const [page] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    return page ? page.focus() : self.clients.openWindow("./");
  };
  event.waitUntil(open());
});
