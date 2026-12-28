/* 設定頁「通知」區：開啟／關閉 App 推播、選通知類型、靜音時段、測試。
   每一列下方標「現在會送到哪裡」：開了 App 通知就走 App，沒開才走 LINE（要有連 LINE）。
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
  var resendBtn = card.querySelector('[data-push-resend]');
  var extra = card.querySelector('[data-push-extra]');
  var quietText = card.querySelector('[data-push-quiet-text]');
  var switches = card.querySelectorAll('[data-push-pref]');
  var toggle = card.querySelector('[data-push-toggle]');
  var hourPickers = card.querySelectorAll('[data-push-hour]');
  var alwaysOpen = card.getAttribute('data-always-open') === '1';
  var publicKey = '';
  var current = {};  // 最近一次的設定，開關切換後就地更新，重算每列的管道標籤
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
    // 設定頁一律展開（沒開 App 通知也要看得到每種提醒走哪裡）；其他地方開啟後收成一行。
    var open = alwaysOpen ? state !== 'loading' : (on && card.getAttribute('data-open') === '1');
    show(extra, open);
    show(toggle, on && !alwaysOpen);
    show(testBtn, on);
    show(disableBtn, on);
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

  // 每種提醒現在會送到哪裡。伺服器的規則：帳號有任何一台 App 通知 → 走 App（管理員可加送 LINE）；
  // 一台都沒有 → 走 LINE（帳號要連著 LINE）。每日簡報的 LINE 版要管理員開通。
  function routes(cfg) {
    var app = (cfg.devices || 0) > 0, line = !!cfg.lineLinked;
    var viaApp = '走 App' + (cfg.lineToo && line ? '＋LINE' : '');
    function pick(receiving, lineOk, offText) {
      if (!receiving) return [offText || '不會收到', 'off'];
      if (app) return [viaApp, 'app'];
      if (line && lineOk) return ['走 LINE', 'line'];
      return [offText || '開 App 通知才收得到', 'off'];
    }
    var dailyOff = cfg.daily && !app ? (line ? (cfg.lineRequested ? '開 App 通知才收得到；LINE 每日推播申請中'
      : '開 App 通知才收得到；LINE 版需管理員開通') : '開 App 通知或綁定 LINE 才收得到') : '';
    var out = {
      daily: cfg.lineDaily ? pick(true, true) : pick(cfg.daily && app, false, dailyOff),
      anomaly: cfg.lineAnomaly ? pick(true, true) : pick(cfg.anomaly && app, false, cfg.anomaly ? '開 App 通知才收得到' : ''),
      leaderboard: app ? [viaApp, 'app'] : (line ? ['走 LINE', 'line'] : ['只在通知台顯示', 'off']),
      exright: app ? ['走 App', 'app'] : ['只在持股頁顯示', 'off'],
      taiex: cfg.taiex && line ? ['走 LINE', 'line'] : (cfg.taiex ? ['帳號沒連 LINE，收不到', 'off'] : ['不會收到', 'off'])
    };
    ['swing', 'monthly', 'trim', 'evExdiv', 'evMaterial', 'evConference', 'evInsider'].forEach(function (k) {
      out[k] = !cfg[k] ? ['不會收到', 'off'] : (app ? ['走 App', 'app'] : ['開 App 通知才收得到', 'off']);
    });
    return out;
  }

  function drawChips() {
    var r = routes(current);
    Array.prototype.forEach.call(card.querySelectorAll('[data-push-chip]'), function (el) {
      var v = r[el.getAttribute('data-push-chip')];
      if (!v) return;
      el.textContent = v[0];
      el.setAttribute('data-kind', v[1]);
    });
  }

  function drawQuiet() {
    if (quietText && current.quietStart != null) {
      quietText.textContent = pad(current.quietStart) + '–' + pad(current.quietEnd) + ' 不打擾';
    }
    Array.prototype.forEach.call(hourPickers, function (el) {
      var v = current[el.getAttribute('data-push-hour')];
      if (v != null) el.value = String(v);
    });
  }

  function applyConfig(cfg) {
    current = Object.assign({}, cfg);
    show(card.querySelector('[data-push-line-row]'), !!cfg.canChooseLine);
    show(card.querySelector('[data-push-taiex-row]'), !!cfg.taiexApproved);
    // 開關顯示「收不收」：LINE 那一半開著也算開。
    var values = {daily: cfg.daily || cfg.lineDaily, anomaly: cfg.anomaly || cfg.lineAnomaly, quiet: cfg.quiet,
                  lineToo: cfg.lineToo, taiex: cfg.taiex, swing: cfg.swing, monthly: cfg.monthly, trim: cfg.trim,
                  evExdiv: cfg.evExdiv, evMaterial: cfg.evMaterial, evConference: cfg.evConference, evInsider: cfg.evInsider};
    Array.prototype.forEach.call(switches, function (el) {
      el.checked = !!values[el.getAttribute('data-push-pref')];
      mark(el);
    });
    drawQuiet();
    drawChips();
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

  function bindSettings() {
    var labels = {daily: '每日盤前簡報', anomaly: '持股關鍵價位', quiet: '靜音時段', lineToo: 'LINE 同時發送',
                  taiex: '月線減碼提醒', swing: '波段每週換', monthly: '波段每月換', trim: '持股加減碼',
                  evExdiv: '快除權息', evMaterial: '重大訊息', evConference: '法說會', evInsider: '董監申報賣股'};
    function remember_current() { var m = recall(); if (m && m.cfg) remember({cfg: current}); }
    Array.prototype.forEach.call(switches, function (el) {
      el.addEventListener('change', function () {
        var key = el.getAttribute('data-push-pref');
        var body = {};
        body[key] = el.checked;
        el.disabled = true;
        mark(el);
        post('/web/api/push/prefs', body).then(function (res) {
          if (!res.ok) throw new Error('save');
          current[key] = el.checked;
          // 關掉就是不收：伺服器同時關掉 LINE 那一半。
          if (key === 'daily' && !el.checked) { current.lineDaily = false; current.lineRequested = false; }
          if (key === 'anomaly' && !el.checked) current.lineAnomaly = false;
          drawChips();
          remember_current();
          say(labels[key] + (el.checked ? '：已開啟' : '：已關閉'));
        }).catch(function () {
          el.checked = !el.checked;
          mark(el);
          say('設定沒有存到，請再試一次。');
        }).then(function () { el.disabled = false; });
      });
    });

    Array.prototype.forEach.call(hourPickers, function (el) {
      el.addEventListener('change', function () {
        var key = el.getAttribute('data-push-hour');
        var before = current[key];
        var body = {};
        body[key] = parseInt(el.value, 10);
        el.disabled = true;
        post('/web/api/push/prefs', body).then(function (res) {
          if (!res.ok) throw new Error('save');
          current[key] = body[key];
          drawQuiet();
          remember_current();
          say('靜音時段：' + pad(current.quietStart) + '–' + pad(current.quietEnd));
        }).catch(function () {
          if (before != null) el.value = String(before);
          say('設定沒有存到，請再試一次。');
        }).then(function () { el.disabled = false; });
      });
    });
  }

  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    var why = /iPhone|iPad/.test(navigator.userAgent) && !isStandalone() ? 'install' : 'unsupported';
    render(why);
    // 這台不能開 App 通知，但其他設定（走 LINE 的提醒、靜音）照樣可以改。
    if (alwaysOpen) bindSettings();
    loadConfig().then(function () { render(why); }).catch(function () {});
    return;
  }
  bindSettings();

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
      var keeper = window.sbPushKeeper;
      return post('/web/api/push/subscribe', {subscription: sub.toJSON(), replaces: keeper ? keeper.last() : ''})
        .then(function (res) { if (res.ok && keeper) keeper.on(sub.endpoint); return res; });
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

  // 打開 App 時自動補好登記（push-keeper.js），畫面跟著改成已開啟。
  document.addEventListener('sb-push-renewed', function () {
    if (!document.contains(card)) return;
    render('on');
    loadConfig().catch(function () {});
  });

  if (disableBtn) disableBtn.addEventListener('click', function () {
    disableBtn.disabled = true;
    if (window.sbPushKeeper) window.sbPushKeeper.off();  // 自己關掉的，打開 App 時不要又補回來
    registration().then(function (reg) { return reg.pushManager.getSubscription(); })
      .then(function (sub) {
        if (!sub) return null;
        var endpoint = sub.endpoint;
        return sub.unsubscribe().then(function () {
          return post('/web/api/push/unsubscribe', {endpoint: endpoint});
        });
      })
      .then(function () { render('off'); return loadConfig().catch(function () { return null; }); })
      .catch(function () { say('關閉失敗，請稍後再試。'); })
      .then(function () { disableBtn.disabled = false; });
  });

  if (testBtn) testBtn.addEventListener('click', function () {
    testBtn.disabled = true;
    post('/web/api/push/test').then(function (res) {
      say(res.ok ? '第一則馬上到。請鎖上手機，一分鐘後會再跳一則。' : '測試通知沒送出，請關閉後重新開啟通知。');
    }).catch(function () { say('測試通知沒送出，請稍後再試。'); })
      .then(function () { testBtn.disabled = false; });
  });

  if (resendBtn) resendBtn.addEventListener('click', function () {
    resendBtn.disabled = true;
    post('/web/api/push/resend').then(function (res) {
      say(res.ok ? '十秒後重送「' + res.title + '」，請現在鎖上手機。'
        : res.reason === 'none' ? '最近七天沒有支撐壓力通知可以重送。' : '沒有送出，請先開啟這台裝置的通知。');
    }).catch(function () { say('沒有送出，請稍後再試。'); })
      .then(function () { resendBtn.disabled = false; });
  });

})();
