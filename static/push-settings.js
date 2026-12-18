/* 通知台上方的「手機推播」卡片：開啟／關閉 App 推播、測試、LINE 是否照送。 */
(function () {
  'use strict';
  var card = document.getElementById('push-settings-card');
  if (!card) return;
  var status = card.querySelector('[data-push-status]');
  var enableBtn = card.querySelector('[data-push-enable]');
  var disableBtn = card.querySelector('[data-push-disable]');
  var testBtn = card.querySelector('[data-push-test]');
  var lineToggle = card.querySelector('[data-push-line-too]');
  var extra = card.querySelector('[data-push-extra]');
  var publicKey = '';

  function show(el, on) { if (el) el.hidden = !on; }
  function say(text) { if (status) status.textContent = text; }

  function post(url, body) {
    return fetch(url, {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})})
      .then(function (r) { return r.json().catch(function () { return {ok: false}; }); });
  }

  function keyBytes(b64) {
    var pad = '='.repeat((4 - b64.length % 4) % 4);
    var raw = atob((b64 + pad).replace(/-/g, '+').replace(/_/g, '/'));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  function isStandalone() {
    return (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) ||
      window.navigator.standalone === true;
  }

  function registration() {
    return navigator.serviceWorker.register('/web/sw.js', {scope: '/web/'})
      .then(function () { return navigator.serviceWorker.ready; });
  }

  function render(subscribed) {
    show(enableBtn, !subscribed);
    show(disableBtn, subscribed);
    show(extra, subscribed);
    say(subscribed ? '這台裝置已開啟推播。價格與異常提醒會直接跳出通知。'
                   : '開啟後，提醒會像一般 App 一樣跳出通知，不必打開 LINE。');
  }

  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    show(enableBtn, false);
    say(/iPhone|iPad/.test(navigator.userAgent) && !isStandalone()
      ? 'iPhone 需要先「加入主畫面」，再從主畫面的台股 BOT 打開這頁，才能開啟推播（iOS 16.4 以上）。'
      : '這個瀏覽器不支援推播通知。');
    return;
  }

  fetch('/web/api/push/config', {credentials: 'same-origin'})
    .then(function (r) { return r.json(); })
    .then(function (cfg) {
      if (!cfg.ok) throw new Error('config');
      publicKey = cfg.publicKey;
      // 只有管理員可以選 LINE 是否同時發送；一般使用者開了 App 推播就只走 App。
      show(card.querySelector('[data-push-line-row]'), !!cfg.canChooseLine);
      if (lineToggle) lineToggle.checked = cfg.lineToo !== false;
      return registration().then(function (reg) { return reg.pushManager.getSubscription(); });
    })
    .then(function (sub) { render(!!sub); })
    .catch(function () { say('推播設定暫時讀不到，請稍後再試。'); show(enableBtn, false); });

  if (enableBtn) enableBtn.addEventListener('click', function () {
    enableBtn.disabled = true;
    say('正在開啟…');
    Notification.requestPermission().then(function (perm) {
      if (perm !== 'granted') throw new Error('denied');
      return registration();
    }).then(function (reg) {
      return reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: keyBytes(publicKey)});
    }).then(function (sub) {
      return post('/web/api/push/subscribe', {subscription: sub.toJSON()});
    }).then(function (res) {
      if (!res.ok) throw new Error('save');
      render(true);
    }).catch(function (err) {
      say(err && err.message === 'denied'
        ? '通知權限被拒絕。請到「設定 › 通知 › 台股 BOT」開啟後再試一次。'
        : '開啟失敗，請稍後再試。');
    }).then(function () { enableBtn.disabled = false; });
  });

  if (disableBtn) disableBtn.addEventListener('click', function () {
    disableBtn.disabled = true;
    registration().then(function (reg) { return reg.pushManager.getSubscription(); })
      .then(function (sub) {
        if (!sub) return null;
        var endpoint = sub.endpoint;
        return sub.unsubscribe().then(function () {
          return post('/web/api/push/unsubscribe', {endpoint: endpoint});
        });
      })
      .then(function () { render(false); })
      .catch(function () { say('關閉失敗，請稍後再試。'); })
      .then(function () { disableBtn.disabled = false; });
  });

  if (testBtn) testBtn.addEventListener('click', function () {
    testBtn.disabled = true;
    post('/web/api/push/test').then(function (res) {
      say(res.ok ? '測試通知已送出，幾秒內會跳出來。' : '測試通知沒送出，請關閉後重新開啟推播。');
    }).catch(function () { say('測試通知沒送出，請稍後再試。'); })
      .then(function () { testBtn.disabled = false; });
  });

  if (lineToggle) lineToggle.addEventListener('change', function () {
    post('/web/api/push/prefs', {lineToo: lineToggle.checked}).then(function (res) {
      if (!res.ok) { lineToggle.checked = !lineToggle.checked; say('設定沒有存到，請再試一次。'); return; }
      say(lineToggle.checked ? 'LINE 與 App 都會收到提醒。' : '之後只用 App 推播，LINE 不再重複發送。');
    });
  });
})();
