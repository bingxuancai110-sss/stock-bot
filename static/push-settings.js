/* 通知台上方的「手機通知」卡片：開啟／關閉 App 推播、選通知類型、測試。
   App 推播人人可用，不占 LINE 額度；「LINE 也同時發送」只有管理員看得到。 */
(function () {
  'use strict';
  var card = document.getElementById('push-settings-card');
  if (!card) return;
  var status = card.querySelector('[data-push-status]');
  var title = card.querySelector('[data-push-title]');
  var badge = card.querySelector('[data-push-badge]');
  var benefits = card.querySelector('[data-push-benefits]');
  var install = card.querySelector('[data-push-install]');
  var enableBtn = card.querySelector('[data-push-enable]');
  var disableBtn = card.querySelector('[data-push-disable]');
  var testBtn = card.querySelector('[data-push-test]');
  var extra = card.querySelector('[data-push-extra]');
  var quietText = card.querySelector('[data-push-quiet-text]');
  var switches = card.querySelectorAll('[data-push-pref]');
  var toggle = card.querySelector('[data-push-toggle]');
  var publicKey = '';
  // 上次看到的狀態與設定存在這台手機上：打開頁面先照它畫，背景再核對，不用每次等「正在讀取」。
  var MEMO = 'stockbot-push-card';
  function recall() { try { return JSON.parse(localStorage.getItem(MEMO) || 'null'); } catch (e) { return null; } }
  function remember(patch) {
    try { localStorage.setItem(MEMO, JSON.stringify(Object.assign(recall() || {}, patch))); } catch (e) {}
  }

  function show(el, on) { if (el) el.hidden = !on; }
  function say(text) { if (status) status.textContent = text; }
  function pad(h) { return (h < 10 ? '0' : '') + h + ':00'; }
  // 開關旁邊同時標「開／關」，不只靠顏色分辨。
  function mark(el) {
    var row = el.closest('.push-row');
    if (row) row.classList.toggle('is-on', !!el.checked);
  }

  function post(url, body) {
    return fetch(url, {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})})
      .then(function (r) { return r.json().catch(function () { return {ok: false}; }); });
  }

  function keyBytes(b64) {
    var p = '='.repeat((4 - b64.length % 4) % 4);
    var raw = atob((b64 + p).replace(/-/g, '+').replace(/_/g, '/'));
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

  function render(state) {
    // state: off | on | install | unsupported | error
    card.setAttribute('data-state', state);
    var on = state === 'on';
    show(badge, on);
    show(benefits, state === 'off' || state === 'install');
    show(enableBtn, state === 'off');
    show(install, state === 'install');
    // 已開啟時設定收起來，卡片只剩一行；按「設定」再展開。
    var open = on && card.getAttribute('data-open') === '1';
    show(extra, open);
    show(toggle, on);
    if (toggle) { toggle.setAttribute('aria-expanded', open ? 'true' : 'false'); toggle.textContent = open ? '收起' : '設定'; }
    if (title) title.textContent = on ? '手機通知' : '開啟手機通知';
    if (state === 'on' || state === 'off') remember({state: state});
    say({
      on: '這台裝置會直接跳出通知。',
      off: '免費、不用 LINE，像一般 App 一樣在手機上跳出提醒。',
      install: 'iPhone 要先把台股 BOT 加入主畫面，才能收通知：',
      unsupported: '這個瀏覽器不支援推播通知，請改用手機主畫面的台股 BOT。',
      error: '通知設定暫時讀不到，請稍後再試。'
    }[state] || '');
  }

  function applyConfig(cfg) {
    show(card.querySelector('[data-push-line-row]'), !!cfg.canChooseLine);
    var values = {daily: cfg.daily, anomaly: cfg.anomaly, quiet: cfg.quiet, lineToo: cfg.lineToo,
                  evExdiv: cfg.evExdiv, evMaterial: cfg.evMaterial, evConference: cfg.evConference, evInsider: cfg.evInsider};
    Array.prototype.forEach.call(switches, function (el) {
      el.checked = !!values[el.getAttribute('data-push-pref')];
      mark(el);
    });
    if (quietText && cfg.quietStart != null) {
      quietText.textContent = pad(cfg.quietStart) + '–' + pad(cfg.quietEnd) + ' 不打擾';
    }
  }

  function loadConfig() {
    return fetch('/web/api/push/config', {credentials: 'same-origin'})
      .then(function (r) { return r.json(); })
      .then(function (cfg) {
        if (!cfg.ok) throw new Error('config');
        publicKey = cfg.publicKey;
        applyConfig(cfg);
        remember({cfg: cfg});
        return cfg;
      });
  }

  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    render(/iPhone|iPad/.test(navigator.userAgent) && !isStandalone() ? 'install' : 'unsupported');
    return;
  }

  var memo = recall();
  if (memo && memo.state) {
    if (memo.cfg) { publicKey = memo.cfg.publicKey || ''; applyConfig(memo.cfg); }
    render(memo.state);
  }

  // 已經註冊過就直接拿，不再重新註冊；設定和訂閱狀態同時查。
  function currentSubscription() {
    var existing = navigator.serviceWorker.getRegistration ? navigator.serviceWorker.getRegistration('/web/') : Promise.resolve(null);
    return existing.then(function (reg) { return reg || registration(); })
      .then(function (reg) { return reg.pushManager.getSubscription(); });
  }
  Promise.all([loadConfig(), currentSubscription()])
    .then(function (both) { render(both[1] ? 'on' : 'off'); })
    .catch(function () { if (!memo || !memo.state) render('error'); });

  if (toggle) toggle.addEventListener('click', function () {
    card.setAttribute('data-open', card.getAttribute('data-open') === '1' ? '0' : '1');
    render('on');
  });

  if (enableBtn) enableBtn.addEventListener('click', function () {
    enableBtn.disabled = true;
    enableBtn.textContent = '開啟中…';
    Notification.requestPermission().then(function (perm) {
      if (perm !== 'granted') throw new Error('denied');
      return registration();
    }).then(function (reg) {
      return reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: keyBytes(publicKey)});
    }).then(function (sub) {
      return post('/web/api/push/subscribe', {subscription: sub.toJSON()});
    }).then(function (res) {
      if (!res.ok) throw new Error('save');
      return loadConfig().catch(function () { return null; });
    }).then(function () {
      card.setAttribute('data-open', '1');
      render('on');
      say('開好了！每日簡報與持股異常已幫你打開，不想收的可以關掉。');
    }).catch(function (err) {
      say(err && err.message === 'denied'
        ? '通知權限被拒絕。請到 iPhone「設定 › 通知 › 台股 BOT」打開後再按一次。'
        : '開啟失敗，請稍後再試。');
    }).then(function () {
      enableBtn.disabled = false;
      enableBtn.textContent = '開啟手機通知';
    });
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
      .then(function () { render('off'); })
      .catch(function () { say('關閉失敗，請稍後再試。'); })
      .then(function () { disableBtn.disabled = false; });
  });

  if (testBtn) testBtn.addEventListener('click', function () {
    testBtn.disabled = true;
    post('/web/api/push/test').then(function (res) {
      say(res.ok ? '測試通知已送出，幾秒內會跳出來。' : '測試通知沒送出，請關閉後重新開啟通知。');
    }).catch(function () { say('測試通知沒送出，請稍後再試。'); })
      .then(function () { testBtn.disabled = false; });
  });

  var labels = {daily: '每日盤前簡報', anomaly: '持股異常提醒', quiet: '夜間靜音', lineToo: 'LINE 同時發送',
                evExdiv: '快除權息', evMaterial: '重大訊息', evConference: '法說會', evInsider: '董監申報賣股'};
  Array.prototype.forEach.call(switches, function (el) {
    el.addEventListener('change', function () {
      var key = el.getAttribute('data-push-pref');
      var body = {};
      body[key] = el.checked;
      el.disabled = true;
      mark(el);
      post('/web/api/push/prefs', body).then(function (res) {
        if (!res.ok) throw new Error('save');
        say(labels[key] + (el.checked ? '：已開啟' : '：已關閉'));
      }).catch(function () {
        el.checked = !el.checked;
        mark(el);
        say('設定沒有存到，請再試一次。');
      }).then(function () { el.disabled = false; });
    });
  });
})();
