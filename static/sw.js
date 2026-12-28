/* 台股 BOT Service Worker
 *
 * - 頁面（含持股、帳戶資料）一律走網路，不存進快取；連不上時改顯示離線頁。
 * - /static/ 底下的樣式、腳本、圖示帶版本號，先用快取、背景再更新，切頁更快。
 * - 其他請求（API、片段、登入）完全不經手。
 */
'use strict';

var VERSION = 'sb-sw-v1';
var SHELL_CACHE = VERSION + '-shell';
var STATIC_CACHE = VERSION + '-static';
var OFFLINE_URL = '/web/offline';
var SHELL_ASSETS = [OFFLINE_URL, '/static/app-icon-192.png?v=4'];
var STATIC_LIMIT = 80;

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then(function (cache) { return cache.addAll(SHELL_ASSETS); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (key) {
        return key.indexOf(VERSION) !== 0;
      }).map(function (key) { return caches.delete(key); }));
    }).then(function () { return self.clients.claim(); })
  );
});

function trimCache(cacheName, limit) {
  return caches.open(cacheName).then(function (cache) {
    return cache.keys().then(function (keys) {
      if (keys.length <= limit) return null;
      return Promise.all(keys.slice(0, keys.length - limit).map(function (key) {
        return cache.delete(key);
      }));
    });
  });
}

function staleWhileRevalidate(event) {
  var request = event.request;
  return caches.open(STATIC_CACHE).then(function (cache) {
    return cache.match(request).then(function (cached) {
      var network = fetch(request).then(function (response) {
        if (response && response.ok && response.type === 'basic') {
          cache.put(request, response.clone())
            .then(function () { return trimCache(STATIC_CACHE, STATIC_LIMIT); })
            .catch(function () {});
        }
        return response;
      });
      if (cached) {
        event.waitUntil(network.catch(function () {}));
        return cached;
      }
      return network;
    });
  });
}

function networkWithOfflineFallback(request) {
  return fetch(request).catch(function () {
    return caches.open(SHELL_CACHE).then(function (cache) {
      return cache.match(OFFLINE_URL);
    }).then(function (offline) {
      return offline || new Response('目前沒有網路連線', {
        status: 503, headers: {'Content-Type': 'text/plain; charset=utf-8'}
      });
    });
  });
}

// 推播服務收下不代表手機有跳出來；跳出後回報一次，伺服器日誌才分得出卡在哪一段。
function receipt(tag, shown) {
  return fetch('/web/api/push/receipt', {
    method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({tag: tag || '', shown: shown, permission: self.Notification ? Notification.permission : ''})
  }).catch(function () {});
}

// ── 推播通知：伺服器送來的 JSON 是 {title, body, url, tag} ──
self.addEventListener('push', function (event) {
  var data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) {
    data = {body: event.data ? event.data.text() : ''};
  }
  var title = data.title || '台股 BOT';
  var options = {
    body: data.body || '',
    icon: '/static/app-icon-192.png?v=4',
    badge: '/static/app-icon-192.png?v=4',
    data: {url: (data.url && data.url.charAt(0) === '/') ? data.url : '/web/notifications'}
  };
  if (data.tag) { options.tag = data.tag; options.renotify = true; }
  event.waitUntil(self.registration.showNotification(title, options).then(function () {
    return receipt(data.tag, true);
  }, function () { return receipt(data.tag, false); }));
});

self.addEventListener('notificationclick', function (event) {
  event.notification.close();
  var target = new URL((event.notification.data && event.notification.data.url) || '/web/notifications',
                       self.location.origin).href;
  event.waitUntil(self.clients.matchAll({type: 'window', includeUncontrolled: true}).then(function (list) {
    for (var i = 0; i < list.length; i++) {
      var client = list[i];
      if (client.url.indexOf(self.location.origin + '/web') === 0 && 'focus' in client) {
        return client.focus().then(function (focused) {
          return focused && 'navigate' in focused ? focused.navigate(target) : focused;
        });
      }
    }
    return self.clients.openWindow(target);
  }));
});

self.addEventListener('fetch', function (event) {
  var request = event.request;
  if (request.method !== 'GET') return;
  var url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (request.mode === 'navigate' && url.pathname.indexOf('/web') === 0) {
    event.respondWith(networkWithOfflineFallback(request));
    return;
  }
  if (url.pathname.indexOf('/static/') === 0 && url.pathname !== '/static/sw.js') {
    event.respondWith(staleWhileRevalidate(event));
  }
});
