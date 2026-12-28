// Runs in the background on the admin's device, so an alert arrives when the page is closed.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  const { title, body } = event.data.json();
  event.waitUntil(self.registration.showNotification(title, { body, icon: "/guardian/icon-192.png", tag: "code", renotify: true }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const open = async () => {
    const pages = await self.clients.matchAll({ type: "window" });
    return pages[0] ? pages[0].focus() : self.clients.openWindow("./");
  };
  event.waitUntil(open());
});
