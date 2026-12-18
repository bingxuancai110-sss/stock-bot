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
var SHELL_ASSETS = [OFFLINE_URL, '/static/app-icon-192.png'];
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
