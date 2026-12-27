// const CACHE_VERSION = 'v2';

// self.addEventListener('install', (event) => {
//   self.skipWaiting();
// });

// self.addEventListener('activate', (event) => {
//   event.waitUntil(clients.claim());
// });

// self.addEventListener('push', function(event) {
//   const data = event.data ? event.data.json() : { title: 'News Feed', body: 'New update!' };
//   event.waitUntil(
//     self.registration.showNotification(data.title, {
//       body: data.body,
//       icon: '/static/icon-192.png',
//       badge: '/static/icon-192.png',
//       data: { url: data.url || '/' }
//     })
//   );
// });

// self.addEventListener('notificationclick', function(event) {
//   event.notification.close();
//   event.waitUntil(clients.openWindow(event.notification.data.url));
// });

// self.addEventListener('push', function(event) {
//   const data = event.data ? event.data.json() : {};
//   const title = data.title || 'News Feed';
//   const options = {
//     body: data.body || 'New update posted!',
//     icon: '/static/icon-192.png',
//     badge: '/static/icon-192.png',
//     data: { url: data.url || '/' }
//   };
//   event.waitUntil(self.registration.showNotification(title, options));
// });

// self.addEventListener('notificationclick', function(event) {
//   event.notification.close();
//   const targetUrl = (event.notification.data && event.notification.data.url) ? event.notification.data.url : '/';
//   event.waitUntil(
//     clients.matchAll({ type: 'window', includeUncontrolled: true }).then(windowClients => {
//       for (let client of windowClients) {
//         if ('focus' in client) {
//           client.navigate(targetUrl);
//           return client.focus();
//         }
//       }
//       if (clients.openWindow) return clients.openWindow(targetUrl);
//     })
//   );
// });

// self.addEventListener('notificationclick', event => {
//   event.notification.close();
//   event.waitUntil(clients.openWindow('/'));
// });

// self.addEventListener('push', event => {
//   let data = { title: 'SA Feed Alert', body: 'New live session or Bible study update!', url: '/' };
//   try {
//     if (event.data) data = Object.assign(data, event.data.json());
//   } catch (e) {
//     if (event.data) data.body = event.data.text();
//   }
//   event.waitUntil(
//     self.registration.showNotification(data.title, {
//       body: data.body,
//       icon: '/static/icon-192.png',
//       badge: '/static/icon-192.png',
//       vibrate: new Array(200, 100, 200),
//       data: { url: data.url || '/' }
//     })
//   );
// });

// self.addEventListener('notificationclick', event => {
//   event.notification.close();
//   const target = (event.notification.data && event.notification.data.url) || '/';
//   event.waitUntil(clients.openWindow(target));
// });

// self.addEventListener('push', event => {
//   let data = { title: 'SA Feed Alert', body: 'New activity on SA Feed!', url: '/' };
//   try {
//     if (event.data) data = Object.assign(data, event.data.json());
//   } catch (e) {
//     if (event.data) data.body = event.data.text();
//   }

//   const dedupeTag = `${data.title}-${data.body}`.slice(0, 60);
//   event.waitUntil(
//     self.registration.showNotification(data.title, {
//       body: data.body,
//       icon: '/static/icon-192.png',
//       badge: '/static/icon-192.png',
//       tag: dedupeTag,
//       renotify: false,
//       data: { url: data.url || '/' }
//     })
//   );
// });

const CACHE_VERSION = 'v5';

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_VERSION).then(cache =>
      cache.addAll([
        new Request('/offline', { cache: 'reload' }),
        new Request('/static/icon-192.png', { cache: 'reload' })
      ])
    ).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener('fetch', event => {
  if (event.request.mode === 'navigate') {
    event.respondWith(
      fetch(event.request).catch(() => caches.match('/offline'))
    );
  } else if (event.request.url.includes('/static/icon-192.png')) {
    event.respondWith(
      caches.match('/static/icon-192.png').then(cached => cached || fetch(event.request))
    );
  }
});


self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_VERSION).map(k => caches.delete(k)))
    ).then(() => clients.claim())
  );
});





self.addEventListener('push', event => {
  let data = { title: 'SA Feed', body: 'New update on SA Feed!', url: '/' };
  try {
    if (event.data) data = Object.assign(data, event.data.json());
  } catch (e) {
    if (event.data) data.body = event.data.text();
  }

  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      icon: '/static/icon-192.png',
      badge: '/static/icon-192.png',
      vibrate: new Array(200, 100, 200),
      tag: 'sa-feed-alert',
      renotify: true,
      data: { url: data.url || '/' }
    })
  );
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  const targetUrl = (event.notification.data && event.notification.data.url) || '/';
  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then(windowClients => {
      for (const client of windowClients) {
        if ('focus' in client) {
          client.navigate(targetUrl);
          return client.focus();
        }
      }
      if (clients.openWindow) return clients.openWindow(targetUrl);
    })
  );
});

