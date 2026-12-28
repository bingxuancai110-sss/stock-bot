/* 主動問「要不要收通知」：不用自己去通知台或設定頁找。
   - 登入：新舊帳號都一登入就問（伺服器給 sb_login 標記），新手問完才開始導覽（onboarding-tour.js）。
   - 平常打開 App：在五個主要分頁或通知台，從下面浮出一張小卡片。
   - 通知台上面另有一列「手機通知還沒開」，這台沒開就一直在，按了隨時打開同一張卡片。
   系統的允許視窗只能由使用者按按鈕觸發，所以先出我們的卡片，按「同意」才跳系統的。
   不煩人：這台開好了、自己關掉過、或系統已封鎖，都不問。按「先不要」隔 7 天再問，
   第二次隔 30 天，第三次起不再問；沒理它就關掉 App 的，隔天再問。重新登入不受這些天數限制。
   改版後 (ROUND) 每支手機都從頭問一次，已經開著的也問，回答過才算；八種都先勾好。
   卡片開著時後面的畫面鎖住，沒有叉叉，一定要按下面的按鈕才會關。 */
(function () {
  'use strict';
  var KEY = 'sb_push_invite_v1', DAY = 86400000, WAITS = [7, 30], FOREVER = 36500;
  var PAGES = /^\/web\/(portfolio|positions|active-etf|workbench|more|notifications)\/?$/;
  var BELL = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15zM10 20.5a2.2 2.2 0 0 0 4 0"/></svg>';
  var TICK = '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.2 4.2L19 7"/></svg>';
  var ua = navigator.userAgent, card = null, publicKey = '', timer = 0;
  var ROUND = '1', on = false;   // ROUND 加一，全部的手機就會再問一次；on = 這台現在開著
  var fresh = /(^|; )sb_login=1/.test(document.cookie), asking = false, after = null;
  var ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  var mobile = ios || /Android/.test(ua);

  function user() { return (document.body && document.body.getAttribute('data-sb-user')) || ''; }
  function load() { try { return JSON.parse(localStorage.getItem(KEY + ':' + user())) || {}; } catch (e) { return {}; } }
  function save(state) { try { localStorage.setItem(KEY + ':' + user(), JSON.stringify(state)); } catch (e) {} }
  function later(days, count) { save({n: count, until: Date.now() + days * DAY}); }
  // 沒回答就離開：隔天再問；當天第一次去通知台還會再問一次 (soft)。
  function shown() { save({n: load().n || 0, until: Date.now() + 0.8 * DAY, soft: atBell() ? 0 : 1}); }
  function atBell() { return /^\/web\/notifications/.test(location.pathname); }
  function roundKey() { return 'sb_push_invite_round:' + user(); }
  function owed() { try { return localStorage.getItem(roundKey()) !== ROUND; } catch (e) { return false; } }
  function answeredRound() { try { localStorage.setItem(roundKey(), ROUND); } catch (e) {} }
  function snoozed() { var state = load(); return !fresh && !(able() && owed()) && Date.now() < (state.until || 0) && !(state.soft && atBell()); }
  function declined() { var n = load().n || 0; later(n < WAITS.length ? WAITS[n] : FOREVER, n + 1); }

  function standalone() {
    return (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || navigator.standalone === true;
  }
  function getJson(url) {
    return fetch(url, {credentials: 'same-origin'}).then(function (r) { if (!r.ok) throw new Error('http'); return r.json(); });
  }

  function able() { return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window; }
  function config() { return getJson('/web/api/push/invite').then(function (cfg) { if (!cfg.ok) throw new Error('config'); return cfg; }); }
  function local() {
    return navigator.serviceWorker.getRegistration('/web/').then(function (reg) { return reg ? reg.pushManager.getSubscription() : null; });
  }

  // 該不該問、問哪一種：'ask' 直接開、'install' 要先加到主畫面、'home' 加過了但現在用的是瀏覽器、'' 不問。
  function decide() {
    if (!user() || snoozed()) return Promise.resolve('');
    if (!able()) {
      if (!mobile || standalone()) return Promise.resolve('');
      // 已經加過主畫面的人平常只是剛好用瀏覽器看，不問；剛登入而且還沒有任何手機在收，才告訴他從主畫面開。
      return config().then(function (cfg) { return !cfg.installed ? 'install' : fresh && !cfg.devices ? 'home' : ''; });
    }
    if (Notification.permission === 'denied' || !window.sbPushKeeper || (window.sbPushKeeper.declined() && !fresh && !owed())) return Promise.resolve('');
    return Promise.all([config(), local()]).then(function (both) {
      on = both[0].devices > 0 && !!both[1];
      if (both[0].devices > 0 && (!mobile || (on && !owed()))) return '';   // 手機已經在收，電腦就不用再問
      use(both[0]);
      return 'ask';
    });
  }
  function use(cfg) { publicKey = cfg.publicKey; suggest(cfg); }
  function ready() { return decide().catch(function () { return ''; }); }

  function button(act, label, primary) {
    return '<button type="button" class="sb-nq-btn ' + (primary ? 'is-primary' : 'is-ghost') + '" data-invite="' + act + '">' + label + '</button>';
  }
  function view(title, body, buttons) {
    return '<div class="sb-nq-k"><em>' + BELL + '手機通知</em></div>' +
      '<h3>' + title + '</h3>' + body + '<div class="sb-nq-f">' + buttons + '</div>';
  }
  // 代號（和設定頁同一組）、名稱、說明。沒選過的人八種都先勾。
  var KINDS = [['anomaly', '關鍵價位', '持股跌破支撐或站上壓力'], ['evExdiv', '除權息', '前一天提醒，寫出約領多少'], ['evConference', '法說會', '開會前一天提醒'],
    ['evMaterial', '重大訊息', '增減資、併購等大事'], ['evInsider', '董監賣股', '申報在市場上賣股時'],
    ['swing', '波段每週換', '收盤後說要買或要賣'], ['monthly', '波段每月換', '一個月選一次股'],
    ['trim', '持股加減碼', '大盤出現賣出或買回訊號']];
  var picks = {};
  function suggest(cfg) { KINDS.forEach(function (k) { picks[k[0]] = owed() || !cfg.chosen || !!cfg[k[0]]; }); }
  function count() { return KINDS.filter(function (k) { return picks[k[0]]; }).length; }
  function savePicks() {
    return fetch('/web/api/push/prefs', {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(picks)})
      .then(function (r) { if (!r.ok) throw new Error('save'); return r.json(); })
      .then(function (res) { if (!res.ok) throw new Error('save'); });
  }
  var VIEWS = {
    ask: function () {
      return view('想收哪些通知？', '<p class="sb-pi-hint">不想收的，點一下取消勾選。</p><ul class="sb-pi-list">' + KINDS.map(function (k) {
        return '<li role="checkbox" tabindex="0" data-kind="' + k[0] + '" aria-checked="' + !!picks[k[0]] + '"><i aria-hidden="true">' + TICK + '</i><b>' + k[1] + '</b><span>' + k[2] + '</span></li>';
      }).join('') + '</ul>' + (Notification.permission === 'granted' ? '' : '<p class="sb-nq-meta">按「同意」後，手機會跳出視窗，請選「允許」。</p>'),
        button('no', on ? '維持原本設定' : '不同意') + button('yes', '同意', true));
    },
    install: function () {
      return view('想收通知，先加到主畫面',
        '<p>' + (ios ? 'iPhone ' : '手機') + '要從主畫面打開台股 BOT，才會跳通知。加好後打開，就會問你要不要開啟。</p>',
        button('no', '先不要') + button('teach', '教我怎麼加', true));
    },
    home: function () {
      return view('從主畫面打開，才能收通知',
        '<p>你現在用的是瀏覽器，' + (ios ? 'iPhone ' : '手機') + '不會跳通知。從主畫面打開台股 BOT 並登入，就會問你要收哪些。</p>',
        button('teach', '找不到圖示') + button('close', '知道了', true));
    },
    on: function () {
      return view('開好了，會收到 ' + count() + ' 種通知', '<p>以後想改，按「下一步」帶你看在哪裡改。</p>', button('where', '下一步', true));
    },
    denied: function () {
      return view('手機沒有允許通知', '<p>' + (ios ? '到 iPhone「設定 › 通知 › 台股 BOT」打開「允許通知」'
        : '到瀏覽器的網站設定，把這個網站的「通知」改成允許') + '，再回來就會自動開好。</p>', button('close', '知道了', true));
    },
    failed: function () {
      return view('這次沒有開成功', '<p>可能是網路不穩，再試一次看看。</p>', button('no', '不同意') + button('yes', '再試一次', true));
    }
  };

  // 鎖住後面：不能點、不能滑，鍵盤也進不去。回傳解鎖的函式。
  function lock(host) {
    var scrim = document.createElement('div'), root = document.documentElement;
    var behind = Array.prototype.filter.call(document.body.children, function (n) { return n !== host && !n.inert; });
    function still(e) {
      var list = e.target.closest && e.target.closest('.sb-pi-list');
      if (!list || list.scrollHeight <= list.clientHeight) e.preventDefault();
    }
    scrim.className = 'sb-pi-scrim';
    document.body.appendChild(scrim);
    behind.forEach(function (n) { n.inert = true; });
    root.classList.add('sb-pi-locked');
    host.setAttribute('aria-modal', 'true');
    [scrim, host].forEach(function (n) { n.addEventListener('touchmove', still, {passive: false}); });
    return function () {
      host.removeEventListener('touchmove', still);
      host.setAttribute('aria-modal', 'false');
      behind.forEach(function (n) { n.inert = false; });
      root.classList.remove('sb-pi-locked');
      scrim.remove();
    };
  }

  // 把卡片畫進 host；結束時呼叫 done()。導覽和單獨跳出的卡片共用。
  function mount(host, mode, done) {
    var answered = false, unlock = lock(host);
    function draw(name) {
      host.innerHTML = VIEWS[name]();
      host.setAttribute('aria-label', host.querySelector('h3').textContent);
      host.classList.remove('is-swap'); void host.offsetWidth; host.classList.add('is-swap');
    }
    function finish(where) { host.onclick = host.onkeydown = null; unlock(); done(where); }
    function toggle(row) {
      var kind = row.getAttribute('data-kind');
      picks[kind] = !picks[kind];
      row.setAttribute('aria-checked', String(picks[kind]));
      host.querySelector('[data-invite=yes]').disabled = !count();
    }
    function agree(hit) {
      hit.disabled = true; hit.textContent = '開啟中…';
      window.sbPushKeeper.enable(publicKey).then(savePicks).then(function () { answered = true; answeredRound(); draw('on'); }, function (err) {
        var why = err && err.message;
        if (why === 'dismissed') { declined(); answeredRound(); finish(); return; }     // 系統視窗被關掉：當作先不要
        answered = why === 'denied';
        if (answered) savePicks().catch(function () {});               // 之後在手機打開時，照這次勾的收
        draw(answered ? 'denied' : 'failed');
      });
    }
    draw(mode);
    if (mode === 'ask') host.querySelector('[data-invite=yes]').disabled = !count();
    shown();
    host.onclick = function (e) {
      var row = e.target.closest && e.target.closest('[data-kind]');
      if (row) { if (!host.querySelector('[data-invite=yes]').textContent.match(/…/)) toggle(row); return; }
      var hit = e.target.closest && e.target.closest('[data-invite]');
      if (!hit) return;
      var act = hit.getAttribute('data-invite');
      if (act === 'yes') { agree(hit); return; }
      if (!answered) declined();
      if (able()) answeredRound();
      if (act === 'teach') after = null;                               // 要離開這一頁，導覽等回來再開始
      finish(act === 'where');
      if (act === 'teach') location.href = '/web/install';
    };
    host.onkeydown = function (e) {
      var row = (e.key === ' ' || e.key === 'Enter') && e.target.closest && e.target.closest('[data-kind]');
      if (row) { e.preventDefault(); row.click(); }
    };
  }

  // 導覽中、有別的視窗開著、正在打字、頁面還在換：先等一下。
  // 剛登入、或導覽在等這張卡：頁面還在載入也先問。
  function free() {
    var first = fresh || !!after, typing = document.activeElement && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    var page = document.getElementById('app-page-content');
    return !document.hidden && !typing && PAGES.test(location.pathname) && !!document.querySelector('.app-bottom-nav, .top-nav') &&
      !document.documentElement.classList.contains('sb-nq-touring') &&
      (first || (!/(^|; )sb_tour=pending/.test(document.cookie) && !(page && page.getAttribute('aria-busy') === 'true'))) && !document.querySelector('dialog[open]') &&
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
      var old = card, next = after; card = null; after = null;
      if (where && window.StockBotTour) window.StockBotTour.whereToChange(next); else if (next) setTimeout(next, 260);
      mark();
      document.dispatchEvent(new CustomEvent('sb-invite-done'));       // 登入時讓這張卡先出來的回顧，現在可以跳了
      old.classList.remove('is-in'); old.classList.add('is-leaving');
      setTimeout(function () { old.remove(); }, 240);
    });
    requestAnimationFrame(function () { if (card) card.classList.add('is-in'); });
  }
  // 問完了（或不用問）：登入標記用掉，在等的導覽接著開始。
  function settle(next) {                                             // next：沒有放卡片
    if (fresh) { fresh = false; document.cookie = 'sb_login=; Max-Age=0; path=/; SameSite=Lax'; }
    if (next && after) { next = after; after = null; next(); }
    if (next) document.dispatchEvent(new CustomEvent('sb-invite-done'));
  }
  function check() {
    clearTimeout(timer);
    if (card || asking) return;
    asking = true;
    ready().then(function (mode) {
      asking = false;
      if (card) return;
      if (mode) place(mode, 240); else settle(true);
    });
  }
  // 決定要問之後，等到畫面空出來才放上去；最多等兩分鐘。
  function place(mode, tries) {
    clearTimeout(timer);
    if (card) return;
    if (free()) { open(mode); settle(); return; }
    if (tries > 0) timer = setTimeout(function () { place(mode, tries - 1); }, 500); else settle(true);
  }
  function soon(ms) { if (card || asking) return; clearTimeout(timer); timer = setTimeout(check, ms); }
  // 新手：先問這張卡，答完再開始導覽。連不上的話四秒後照樣開始。
  function first(next) {
    after = next;
    if (!card) check();
    setTimeout(function () { if (!card && after === next) { after = null; next(); } }, 4000);
  }

  // 通知台那一列「手機通知還沒開」：這台收不到才出現，樣式在 notification_center.py。
  var phones = null;
  function mark() {
    if (!user() || !mobile) return;
    var off = !able() ? Promise.resolve(!standalone() && atBell() && (phones || (phones = config())).then(function (cfg) { return !cfg.devices; }))
      : Notification.permission !== 'granted' ? Promise.resolve(true) : local().then(function (sub) { return !sub; });
    off.catch(function () { phones = null; return false; }).then(function (is) { document.documentElement.classList.toggle('sb-push-off', !!is); });
  }
  // 自己按的：不管隔幾天、之前有沒有關掉，都打開。
  function byHand(row) {
    if (card || row.getAttribute('aria-busy') === 'true') return;
    clearTimeout(timer);
    row.setAttribute('aria-busy', 'true');
    config().then(function (cfg) {
      on = false;                                                      // 這一列只在沒開的手機出現
      use(cfg);
      if (!card) open(!able() ? (cfg.installed ? 'home' : 'install') : Notification.permission === 'denied' ? 'denied' : 'ask');
    }).catch(function () { location.href = '/web/settings?s=notify'; }).then(function () { row.removeAttribute('aria-busy'); });
  }
  document.addEventListener('click', function (e) {
    var row = e.target.closest && e.target.closest('[data-push-open]');
    if (row) byHand(row);
  });
  function arrived() { mark(); if (atBell()) soon(600); }

  window.sbPushInvite = {ready: ready, mount: mount, shown: shown, first: first};
  document.addEventListener('sb-tour-closed', function () { soon(900); });
  document.addEventListener('sb-push-renewed', mark);
  document.addEventListener('stockbot:noticesready', arrived);
  document.addEventListener('stockbot:pagecontentready', arrived);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) { mark(); soon(1500); } });
  mark();
  // 剛登入馬上問；平常比「回顧」自動播放晚一點，讓它先跳，看完再問。
  if (fresh) soon(200);
  else if (document.readyState === 'complete') soon(2500); else window.addEventListener('load', function () { soon(2500); });
})();
