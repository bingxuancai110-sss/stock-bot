/* 手機通知的登記會自己失效（iPhone 清掉、推播服務停用），而且不會有任何提示，
   所以每次打開 App 都看一眼：開過通知、又沒有自己關掉的裝置，登記不見就悄悄補上。
   不會跳出權限詢問；權限被拿掉的手機不動。 */
(function () {
  'use strict';
  var WANT = 'stockbot-push-want';          // 1 = 這台開著，0 = 使用者自己關掉
  var LAST = 'stockbot-push-endpoint';      // 這台上次的登記，補新的時候請伺服器把它刪掉
  var CHECKED = 'stockbot-push-checked';    // 上次問伺服器的時間；登記還在的話一天問一次就好
  var TRIED = 'stockbot-push-tried';        // 上次補登記的時間；失敗也要隔一陣子再試
  var DAY = 86400000, RETRY = 600000, busy = false;

  function read(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function write(key, value) { try { localStorage.setItem(key, String(value)); } catch (e) {} }
  function within(key, span) { var gone = Date.now() - Number(read(key) || 0); return gone >= 0 && gone < span; }

  function post(url, body) {
    return fetch(url, {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})
      .then(function (r) { if (!r.ok) throw new Error('http'); return r.json(); });
  }

  function keyBytes(b64) {
    var raw = atob((b64 + '='.repeat((4 - b64.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/'));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  var keeper = window.sbPushKeeper = {
    on: function (endpoint) { write(WANT, 1); write(LAST, endpoint); write(CHECKED, Date.now()); },
    off: function () { write(WANT, 0); },
    last: function () { return read(LAST) || ''; },
    declined: function () { return read(WANT) === '0'; },
    enable: enable
  };

  // 使用者按了「開啟」：要權限、登記、告訴伺服器。設定頁和詢問卡片共用；一定要直接在按鈕的點擊裡呼叫。
  function enable(publicKey) {
    return Notification.requestPermission().then(function (perm) {
      // 被擋住的先記得他想開：之後到手機設定改成允許，回到 App 就會自動補上登記。
      if (perm === 'denied') write(WANT, 1);
      if (perm !== 'granted') throw new Error(perm === 'denied' ? 'denied' : 'dismissed');
      return navigator.serviceWorker.register('/web/sw.js', {scope: '/web/'});
    }).then(function () { return navigator.serviceWorker.ready; }).then(function (reg) {
      return reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: keyBytes(publicKey)});
    }).then(function (sub) {
      return post('/web/api/push/subscribe', {subscription: sub.toJSON(), replaces: keeper.last()}).then(function (res) {
        if (!res.ok) throw new Error('save');
        keeper.on(sub.endpoint);
      });
    });
  }

  function renew(reg, publicKey) {
    write(TRIED, Date.now());
    return reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: keyBytes(publicKey)})
      .then(function (sub) {
        if (read(WANT) === '0') return sub.unsubscribe();   // 補到一半時使用者按了關閉
        return post('/web/api/push/subscribe', {subscription: sub.toJSON(), replaces: keeper.last(), renewed: true})
          .then(function (res) {
            if (!res.ok) throw new Error('save');
            keeper.on(sub.endpoint);
            document.dispatchEvent(new CustomEvent('sb-push-renewed'));
          });
      });
  }

  function check() {
    if (busy || !('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) return;
    if (Notification.permission !== 'granted' || read(WANT) === '0') return;
    busy = true;
    navigator.serviceWorker.getRegistration('/web/').then(function (reg) {
      // 開過通知的裝置，連背景程式都被清掉時要重新裝上。
      if (reg || read(WANT) !== '1') return reg;
      return navigator.serviceWorker.register('/web/sw.js', {scope: '/web/'}).then(function () { return navigator.serviceWorker.ready; });
    }).then(function (reg) {
      if (!reg) return null;
      return reg.pushManager.getSubscription().then(function (sub) {
        if (!sub && (read(WANT) !== '1' || within(TRIED, RETRY))) return null;
        if (sub && within(CHECKED, DAY) && keeper.last() === sub.endpoint) return null;
        return post('/web/api/push/check', {endpoint: sub ? sub.endpoint : ''}).then(function (res) {
          if (!res.ok) return null;
          if (!sub) return renew(reg, res.publicKey);
          if (res.state === 'known') return keeper.on(sub.endpoint);
          // 伺服器沒有這筆：通常是推播服務說它失效而刪掉的，要換一筆新的。別的帳號的登記不動。
          if (res.state !== 'missing' || read(WANT) !== '1' || within(TRIED, RETRY)) return null;
          return sub.unsubscribe().then(function () { return renew(reg, res.publicKey); });
        });
      });
    }).catch(function () {}).then(function () { busy = false; });
  }

  document.addEventListener('visibilitychange', function () { if (!document.hidden) check(); });
  if (document.readyState === 'complete') check(); else window.addEventListener('load', check);
})();
