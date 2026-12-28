/* 主動問「要不要收通知」：不用自己去通知台或設定頁找。
   - 已經有帳號的人：登入或打開 App，在五個主要分頁上從下面浮出一張小卡片。
   - 新手：導覽最後一步問；中途跳過導覽的，關掉導覽後就問（onboarding-tour.js）。
   系統的允許視窗只能由使用者按按鈕觸發，所以先出我們的卡片，按「同意」才跳系統的。
   不煩人：這台開好了、自己關掉過、或系統已封鎖，都不問。按「先不要」隔 7 天再問，
   第二次隔 30 天，第三次起不再問；沒理它就關掉 App 的，隔天再問。 */
(function () {
  'use strict';
  var KEY = 'sb_push_invite_v1', DAY = 86400000, WAITS = [7, 30], FOREVER = 36500;
  var PAGES = /^\/web\/(portfolio|positions|active-etf|workbench|more)\/?$/;
  var BELL = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15zM10 20.5a2.2 2.2 0 0 0 4 0"/></svg>';
  var CROSS = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
  var TICK = '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.2 4.2L19 7"/></svg>';
  var ua = navigator.userAgent, card = null, publicKey = '', timer = 0;
  var ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  var mobile = ios || /Android/.test(ua);

  function user() { return (document.body && document.body.getAttribute('data-sb-user')) || ''; }
  function load() { try { return JSON.parse(localStorage.getItem(KEY + ':' + user())) || {}; } catch (e) { return {}; } }
  function save(state) { try { localStorage.setItem(KEY + ':' + user(), JSON.stringify(state)); } catch (e) {} }
  function later(days, count) { save({n: count, until: Date.now() + days * DAY}); }
  function shown() { later(0.8, load().n || 0); }                       // 沒回答就離開：隔天再問
  function declined() { var n = load().n || 0; later(n < WAITS.length ? WAITS[n] : FOREVER, n + 1); }

  function standalone() {
    return (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || navigator.standalone === true;
  }
  function getJson(url) {
    return fetch(url, {credentials: 'same-origin'}).then(function (r) { if (!r.ok) throw new Error('http'); return r.json(); });
  }

  // 該不該問、問哪一種：'ask' 直接開、'install' 要先加到主畫面、'' 不問。
  function decide() {
    if (!user() || Date.now() < (load().until || 0)) return Promise.resolve('');
    if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
      if (!mobile || standalone()) return Promise.resolve('');
      // 已經加過主畫面的人只是剛好用瀏覽器看，等他從主畫面打開再問。
      return getJson('/web/api/app-install').then(function (res) { return res.ok && !res.installed ? 'install' : ''; });
    }
    if (Notification.permission === 'denied' || !window.sbPushKeeper || window.sbPushKeeper.declined()) return Promise.resolve('');
    return Promise.all([getJson('/web/api/push/config'), navigator.serviceWorker.getRegistration('/web/').then(function (reg) {
      return reg ? reg.pushManager.getSubscription() : null;
    })]).then(function (both) {
      var cfg = both[0], elsewhere = (cfg.devices || 0) > 0;
      if (!cfg.ok || (elsewhere && (both[1] || !mobile))) return '';    // 手機已經在收，電腦就不用再問
      publicKey = cfg.publicKey;
      suggest(cfg);
      return 'ask';
    });
  }
  function ready() { return decide().catch(function () { return ''; }); }

  function button(act, label, primary) {
    return '<button type="button" class="sb-nq-btn ' + (primary ? 'is-primary' : 'is-ghost') + '" data-invite="' + act + '">' + label + '</button>';
  }
  function view(title, body, buttons) {
    return '<div class="sb-nq-k"><em>' + BELL + '手機通知</em>' +
      '<button type="button" class="sb-nq-x" data-invite="close" aria-label="關閉">' + CROSS + '</button></div>' +
      '<h3>' + title + '</h3>' + body + '<div class="sb-nq-f">' + buttons + '</div>';
  }
  // 代號（和設定頁同一組）、名稱、說明、第一次問時要不要先勾。
  var KINDS = [['anomaly', '關鍵價位', '持股跌破支撐或站上壓力', 1], ['daily', '盤前簡報', '交易日早上一則', 1],
    ['evExdiv', '除權息', '前一天提醒，寫出約領多少', 1], ['evConference', '法說會', '開會前一天提醒', 1],
    ['evMaterial', '重大訊息', '增減資、併購等大事', 1], ['evInsider', '董監賣股', '申報在市場上賣股時', 1],
    ['swing', '波段每週換', '收盤後說要買或要賣', 0], ['monthly', '波段每月換', '一個月選一次股', 0],
    ['trim', '持股加減碼', '大盤出現賣出或買回訊號', 0]];
  var picks = {};
  function suggest(cfg) { KINDS.forEach(function (k) { picks[k[0]] = cfg.chosen ? !!cfg[k[0]] : !!(k[3] || cfg[k[0]]); }); }
  function count() { return KINDS.filter(function (k) { return picks[k[0]]; }).length; }
  function savePicks() {
    return fetch('/web/api/push/prefs', {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(picks)})
      .then(function (r) { if (!r.ok) throw new Error('save'); return r.json(); })
      .then(function (res) { if (!res.ok) throw new Error('save'); });
  }
  var VIEWS = {
    ask: function () {
      return view('想收哪些通知？', '<p class="sb-pi-hint">點一下就能勾選或取消。</p><ul class="sb-pi-list">' + KINDS.map(function (k) {
        return '<li role="checkbox" tabindex="0" data-kind="' + k[0] + '" aria-checked="' + !!picks[k[0]] + '"><i aria-hidden="true">' + TICK + '</i><b>' + k[1] + '</b><span>' + k[2] + '</span></li>';
      }).join('') + '</ul><p class="sb-nq-meta">按「同意」後，手機會跳出視窗，請選「允許」。</p>',
        button('no', '先不要') + button('yes', '同意', true));
    },
    install: function () {
      return view('想收通知，先加到主畫面',
        '<p>' + (ios ? 'iPhone ' : '手機') + '要從主畫面打開台股 BOT，才會跳通知。加好後打開，就會問你要不要開啟。</p>',
        button('no', '先不要') + button('teach', '教我怎麼加', true));
    },
    on: function () {
      return view('開好了，會收到 ' + count() + ' 種通知', '<p>以後想改，按「下一步」帶你看在哪裡改。</p>', button('where', '下一步', true));
    },
    denied: function () {
      return view('手機沒有允許通知', '<p>' + (ios ? '到 iPhone「設定 › 通知 › 台股 BOT」打開「允許通知」'
        : '到瀏覽器的網站設定，把這個網站的「通知」改成允許') + '，再回來就會自動開好。</p>', button('close', '知道了', true));
    },
    failed: function () {
      return view('這次沒有開成功', '<p>可能是網路不穩，再試一次看看。</p>', button('no', '先不要') + button('yes', '再試一次', true));
    }
  };

  // 把卡片畫進 host；結束時呼叫 done()。導覽和單獨跳出的卡片共用。
  function mount(host, mode, done) {
    var answered = false;
    function draw(name) {
      host.innerHTML = VIEWS[name]();
      host.setAttribute('aria-label', host.querySelector('h3').textContent);
      host.classList.remove('is-swap'); void host.offsetWidth; host.classList.add('is-swap');
    }
    function finish(where) { host.onclick = host.onkeydown = null; done(where); }
    function toggle(row) {
      var kind = row.getAttribute('data-kind');
      picks[kind] = !picks[kind];
      row.setAttribute('aria-checked', String(picks[kind]));
      host.querySelector('[data-invite=yes]').disabled = !count();
    }
    function agree(hit) {
      hit.disabled = true; hit.textContent = '開啟中…';
      window.sbPushKeeper.enable(publicKey).then(savePicks).then(function () { answered = true; draw('on'); }, function (err) {
        var why = err && err.message;
        if (why === 'dismissed') { declined(); finish(); return; }     // 系統視窗被關掉：當作先不要
        answered = why === 'denied';
        if (answered) savePicks().catch(function () {});               // 之後在手機打開時，照這次勾的收
        draw(answered ? 'denied' : 'failed');
      });
    }
    draw(mode);
    shown();
    host.onclick = function (e) {
      var row = e.target.closest && e.target.closest('[data-kind]');
      if (row) { if (!host.querySelector('[data-invite=yes]').textContent.match(/…/)) toggle(row); return; }
      var hit = e.target.closest && e.target.closest('[data-invite]');
      if (!hit) return;
      var act = hit.getAttribute('data-invite');
      if (act === 'yes') { agree(hit); return; }
      if (!answered) declined();
      finish(act === 'where');
      if (act === 'teach') location.href = '/web/install';
    };
    host.onkeydown = function (e) {
      var row = (e.key === ' ' || e.key === 'Enter') && e.target.closest && e.target.closest('[data-kind]');
      if (row) { e.preventDefault(); row.click(); }
    };
  }

  // 導覽中、有別的視窗開著、正在打字、頁面還在換：先等一下。
  function free() {
    var typing = document.activeElement && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    var page = document.getElementById('app-page-content');
    return !document.hidden && !typing && PAGES.test(location.pathname) && !!document.querySelector('.app-bottom-nav, .top-nav') &&
      !document.documentElement.classList.contains('sb-nq-touring') && !/(^|; )sb_tour=pending/.test(document.cookie) &&
      !(page && page.getAttribute('aria-busy') === 'true') && !document.querySelector('dialog[open]') &&
      !Array.prototype.some.call(document.querySelectorAll('[aria-modal="true"]'), function (n) { return n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden'; });
  }
  function open(mode) {
    var nav = document.querySelector('.app-bottom-nav');
    var box = nav && nav.getBoundingClientRect(), low = box && box.height ? window.innerHeight - box.top + 8 : 16;
    card = document.createElement('div');
    card.className = 'sb-nq sb-nq-float is-low sb-pi';
    card.setAttribute('role', 'dialog');
    card.style.setProperty('--sb-nq-low', Math.max(16, low) + 'px');
    document.body.appendChild(card);
    mount(card, mode, function (where) {
      if (where && window.StockBotTour) window.StockBotTour.whereToChange();
      var old = card; card = null;
      old.classList.remove('is-in'); old.classList.add('is-leaving');
      setTimeout(function () { old.remove(); }, 240);
    });
    requestAnimationFrame(function () { if (card) card.classList.add('is-in'); });
  }
  function check(tries) {
    clearTimeout(timer);
    if (card || !user() || Date.now() < (load().until || 0)) return;
    if (!free()) { if (tries > 0) timer = setTimeout(function () { check(tries - 1); }, 3000); return; }
    ready().then(function (mode) {
      if (!mode || card) return;
      if (free()) open(mode); else if (tries > 0) timer = setTimeout(function () { check(tries - 1); }, 3000);
    });
  }
  function soon(ms) { clearTimeout(timer); timer = setTimeout(function () { check(20); }, ms); }

  window.sbPushInvite = {ready: ready, mount: mount, shown: shown};
  document.addEventListener('sb-tour-closed', function () { soon(900); });
  document.addEventListener('visibilitychange', function () { if (!document.hidden) soon(1500); });
  // 比「回顧」自動播放晚一點，讓它先跳，看完再問。
  if (document.readyState === 'complete') soon(2500); else window.addEventListener('load', function () { soon(2500); });
})();
