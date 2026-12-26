// Shows notifications. It does not cache anything, so the page stays fresh.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(clients.claim()));
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data.json(); } catch (err) {}
  e.waitUntil(registration.showNotification(d.title || 'F&O Screener',
    {body: d.body || '', icon: 'icon-192.png', data: {page: d.page || '/'}}));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const page = new URL(e.notification.data.page, location.origin).href;
  e.waitUntil(clients.matchAll({type: 'window', includeUncontrolled: true}).then(list => {
    if (!list.length) return clients.openWindow(page);
    list[0].postMessage({page});
    return list[0].focus();
  }));
});
