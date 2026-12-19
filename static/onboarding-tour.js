/*
 * 新手導覽：歡迎視窗（3 張卡）+ 聚光灯 5 步。
 * - 新註冊帳號：伺服器設 cookie sb_tour=pending，第一次進站自動開始。
 * - 任何人：網址帶 ?tour=1，或點 [data-sb-tour-start] 按鈕可重看。
 * - 看完或跳過後記在 localStorage（同一台裝置不再自動出現），並清掉 cookie。
 * 導覽只畫在 body 最外層，不改頁面內容；底部導航 8 格或 5 格都能對上（以 data-app-nav-key 找目標）。
 */
(function () {
  'use strict';
  var DONE_KEY = 'sb_tour_done_v1';
  var root = null, step = -1, lastFocus = null, rafId = 0;

  var SLIDES = [
    { icon: 'M3 17l5-5 4 4 8-8M14 8h6v6', kicker: '歡迎加入', title: '台股 BOT 是你的投資工作台',
      text: '大盤、個股、持股損益、選股線索都在同一個地方。先花 30 秒認識一下，之後會順手很多。' },
    { icon: 'M4 5h16v14H4zM8 9h8M8 13h5', kicker: '記下持股', title: '新增持股，自動算損益',
      text: '輸入股票、股數和成本，市值、損益、配置比例與組合走勢都會自動整理。' },
    { icon: 'M10.8 18a7.2 7.2 0 1 1 0-14.4 7.2 7.2 0 0 1 0 14.4zM16 16l5 5', kicker: '找到線索', title: '選股與 ETF 動向一次看',
      text: '用選股工作台看黑馬、籌碼與轉折；主動式 ETF 每天買賣了什麼，也幫你整理好。' }
  ];

  // 每一步：page = 底部導航的 key（要先切到那一頁）、sel = 要框起來的元件（依序嘗試）、text 說明。
  // 找不到元件時（例如沒有持股、版面改了）就只顯示說明氣泡，不會卡住。
  var STEPS = [
    { page: 'portfolio', path: '/web/portfolio', sel: ['[data-home-privacy-card]', '#hv2 .hv2-sec.first', '#hv2 .hv2-sec'], chapter: '今日', title: '總市值與今日損益', text: '一進來先看你整體賺賠。點右上的眼睛，可以把金額藏起來。' },
    { page: 'portfolio', path: '/web/portfolio', sel: ['.hv2-cmp', '.home-quote-quality'], chapter: '今日', title: '大盤對照', text: '加權指數、你的組合、相對大盤，一眼看出今天贏還是輸大盤。' },
    { page: 'portfolio', path: '/web/portfolio', sel: ['.hv2-feature-section', '.hv2-feature-launcher'], chapter: '今日', title: '捷徑', text: '個股比較、我的持股、智慧選股、排行榜，一點就到。' },
    { page: 'portfolio', path: '/web/portfolio', sel: ['.home-impact-section'], chapter: '今日', title: '今日組合貢獻', text: '今天是哪幾檔在賺、哪幾檔在拖累你的組合。' },
    { page: 'positions', path: '/web/positions', sel: ['.p3-hero'], chapter: '持股', title: '組合 vs 加權走勢', text: '實線是你的組合，虛線是加權指數。可以切換 1月、3月、今年、1年、全部。' },
    { page: 'positions', path: '/web/positions', sel: ['.position-allocation', '#portfolio-v2 .allocation'], chapter: '持股', title: '資產配置', text: '比例條含現金，點下面的標籤看那一檔佔多少。再下面有持有成本與已實現損益。' },
    { page: 'positions', path: '/web/positions', sel: ['.p3-add', '[data-p2-add]'], chapter: '持股', title: '新增交易', text: '按 ＋ 記錄買賣。只記錄在你的組合裡，不會送出任何券商委託。' },
    { page: 'positions', path: '/web/positions', sel: ['.p2-holdings', '#p2-panel-current'], chapter: '持股', title: '持股清單', text: '一行一檔，點一列展開看走勢與操作。可以依市值、今日漲跌、報酬率排序。' },
    { page: 'active_etf', path: '/web/active-etf', sel: ['[data-etf-subnav]', '.etf-subnav'], chapter: '主動ETF', title: '五個分頁', text: '雷達、日報、訊號、反查、影子基金。往下滑時，它會收進標題列。' },
    { page: 'active_etf', path: '/web/active-etf', sel: ['.etf-radar-overview', '.etf-radar-breadth', '.etf-radar', '.etf-radar-status'], chapter: '主動ETF', title: '雷達', text: '主動式 ETF 今天整體漲跌、經理人加碼與減碼的檔數，比例條一眼看出來。' },
    { page: 'screener', path: '/web/workbench', sel: ['.wb-tabs', '.wb-asset-tabs'], chapter: '選股', title: '策略分類', text: '黑馬、雷達、轉折、籌碼……數字是符合條件的檔數，點了就切換。' },
    { page: 'screener', path: '/web/workbench', sel: ['.wb-row-wrap', '.wb-rich-row', '.wb-row', '.wb-table'], chapter: '選股', title: '分數與理由', text: '左邊是分數，下面的小標籤是為什麼上榜。點一列可以看完整分析。' },
    { page: 'more', path: '/web/more', sel: ['.mp-group'], chapter: '更多', title: '常用與工具', text: '個股比較、排行榜、產業地圖、加減碼規劃、交易紀錄，都收在這裡。' },
    { page: 'more', path: '/web/more', sel: ['[data-sb-tour-start]', '.mp-page'], chapter: '更多', title: '換風格・重看導覽', text: '「外觀與帳號」可以換網站風格、切深色；想再看一次導覽，就從這裡。' }
  ];
  var curTarget = null, navToken = 0;

  function done() { try { return localStorage.getItem(DONE_KEY) === '1'; } catch (e) { return false; } }
  function markDone() {
    try { localStorage.setItem(DONE_KEY, '1'); } catch (e) {}
    document.cookie = 'sb_tour=; Max-Age=0; path=/; SameSite=Lax';
  }
  function pending() { return /(?:^|;\s*)sb_tour=pending(?:;|$)/.test(document.cookie); }
  function urlAsks() {
    try { return new URLSearchParams(location.search).get('tour') === '1'; } catch (e) { return false; }
  }
  function clearUrlFlag() {
    try {
      var u = new URL(location.href);
      if (u.searchParams.has('tour')) { u.searchParams.delete('tour'); history.replaceState(history.state, '', u.toString()); }
    } catch (e) {}
  }
  function icon(d) {
    return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
  }
  function el(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }

  function visible(n) {
    if (!n) return false;
    var r = n.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) return false;
    var s = getComputedStyle(n);
    if (s.visibility === 'hidden' || s.display === 'none') return false;
    return !n.closest('[hidden],[inert]');
  }
  function targetFor(key) {
    var list = document.querySelectorAll('.app-bottom-nav a[data-app-nav-key="' + key + '"], .top-nav a[data-app-nav-key="' + key + '"]');
    for (var i = 0; i < list.length; i++) if (visible(list[i])) return list[i];
    return null;
  }
  function availableSteps() { return STEPS; }

  function close(finished) {
    if (!root) return;
    markDone();
    clearUrlFlag();
    cancelAnimationFrame(rafId);
    window.removeEventListener('resize', place);
    window.removeEventListener('scroll', place, true);
    document.removeEventListener('keydown', onKey, true);
    var r = root; root = null; step = -1;
    r.classList.add('is-leaving');
    setTimeout(function () { r.remove(); }, 220);
    document.documentElement.classList.remove('sb-tour-open');
    if (lastFocus && lastFocus.focus) { try { lastFocus.focus(); } catch (e) {} }
    syncQuest();
    if (finished && window.StockBotFeedback && window.StockBotFeedback.toast) {
      try { window.StockBotFeedback.toast('導覽完成，隨時可在「更多」重看'); } catch (e) {}
    }
  }

  function onKey(e) {
    if (!root) return;
    if (e.key === 'Escape') { e.preventDefault(); close(false); return; }
    if (step >= 0) {
      if (e.key === 'ArrowRight') { e.preventDefault(); go(step + 1); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); go(step - 1); }
    }
    if (e.key === 'Tab') {
      var f = root.querySelectorAll('button:not([disabled]),a[href]');
      f = Array.prototype.filter.call(f, function (n) { return n.offsetParent !== null; });
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }

  /* ───── 歡迎視窗 ───── */
  function showWelcome() {
    var steps = availableSteps();
    var dialog = el('div', 'sb-tour-welcome');
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-labelledby', 'sb-tour-welcome-title');
    var track = el('div', 'sb-tour-slides');
    SLIDES.forEach(function (s, i) {
      var slide = el('section', 'sb-tour-slide',
        '<div class="sb-tour-art">' + icon(s.icon) + '<i></i><i></i><i></i></div>' +
        '<p class="sb-tour-kicker">' + s.kicker + '</p>' +
        '<h2' + (i === 0 ? ' id="sb-tour-welcome-title"' : '') + '>' + s.title + '</h2>' +
        '<p class="sb-tour-text">' + s.text + '</p>');
      slide.setAttribute('aria-label', (i + 1) + ' / ' + SLIDES.length);
      track.appendChild(slide);
    });
    var dots = el('div', 'sb-tour-dots');
    SLIDES.forEach(function (_, i) {
      var b = el('button', i === 0 ? 'on' : '');
      b.type = 'button';
      b.setAttribute('aria-label', '第 ' + (i + 1) + ' 張');
      b.addEventListener('click', function () { track.scrollTo({ left: i * track.clientWidth, behavior: 'smooth' }); });
      dots.appendChild(b);
    });
    var actions = el('div', 'sb-tour-actions');
    var skip = el('button', 'sb-tour-btn is-ghost', '先跳過'); skip.type = 'button';
    var next = el('button', 'sb-tour-btn is-primary', '下一張'); next.type = 'button';
    actions.appendChild(skip); actions.appendChild(next);
    dialog.appendChild(el('button', 'sb-tour-x', '<span aria-hidden="true">×</span>'));
    dialog.lastChild.type = 'button';
    dialog.lastChild.setAttribute('aria-label', '關閉導覽');
    dialog.lastChild.addEventListener('click', function () { close(false); });
    dialog.appendChild(track); dialog.appendChild(dots); dialog.appendChild(actions);

    function current() { return Math.round(track.scrollLeft / Math.max(1, track.clientWidth)); }
    function sync() {
      var i = current();
      Array.prototype.forEach.call(dots.children, function (d, k) { d.classList.toggle('on', k === i); d.setAttribute('aria-current', k === i ? 'step' : 'false'); });
      var last = i >= SLIDES.length - 1;
      next.textContent = last ? (steps.length ? '開始導覽 →' : '開始使用') : '下一張';
    }
    track.addEventListener('scroll', function () { cancelAnimationFrame(rafId); rafId = requestAnimationFrame(sync); }, { passive: true });
    skip.addEventListener('click', function () { close(false); });
    next.addEventListener('click', function () {
      var i = current();
      if (i < SLIDES.length - 1) { track.scrollTo({ left: (i + 1) * track.clientWidth, behavior: 'smooth' }); return; }
      if (!steps.length) { close(true); return; }
      dialog.classList.add('is-leaving');
      setTimeout(function () { dialog.remove(); go(0); }, 180);
    });
    root.appendChild(dialog);
    sync();
    setTimeout(function () { next.focus(); }, 60);
  }

  /* ───── 聚光燈 ───── */
  var spot, bubble, dim;
  function holePath(x, y, w, h, r) {
    var W = window.innerWidth, H = window.innerHeight;
    return "path(evenodd, 'M0 0H" + W + "V" + H + "H0Z M" + (x + r) + ' ' + y + 'H' + (x + w - r) + 'A' + r + ' ' + r + ' 0 0 1 ' + (x + w) + ' ' + (y + r) +
      'V' + (y + h - r) + 'A' + r + ' ' + r + ' 0 0 1 ' + (x + w - r) + ' ' + (y + h) + 'H' + (x + r) + 'A' + r + ' ' + r + ' 0 0 1 ' + x + ' ' + (y + h - r) +
      'V' + (y + r) + 'A' + r + ' ' + r + ' 0 0 1 ' + (x + r) + ' ' + y + "Z')";
  }
  function ensureSpot() {
    if (spot) return;
    dim = el('div', 'sb-tour-dim');
    dim.setAttribute('aria-hidden', 'true');
    root.appendChild(dim);
    spot = el('div', 'sb-tour-spot');
    spot.setAttribute('aria-hidden', 'true');
    bubble = el('div', 'sb-tour-bubble');
    bubble.setAttribute('role', 'dialog');
    bubble.setAttribute('aria-modal', 'true');
    bubble.setAttribute('aria-live', 'polite');
    root.appendChild(spot); root.appendChild(bubble);
  }

  function pathOf(href) { try { return new URL(href, location.href).pathname; } catch (e) { return ''; } }
  function findTarget(sels) {
    for (var k = 0; k < sels.length; k++) {
      var list = document.querySelectorAll(sels[k]);
      for (var j = 0; j < list.length; j++) if (visible(list[j]) && !root.contains(list[j])) return list[j];
    }
    return null;
  }
  // 切到該頁（已在該頁就不動），等元件出現（最多 6 秒），再捲到畫面中央。
  function prepare(s, token, cb) {
    var link = document.querySelector('.app-bottom-nav a[data-app-nav-key="' + s.page + '"], .top-nav a[data-app-nav-key="' + s.page + '"]');
    var here = location.pathname.replace(/\/$/, '');
    var want = (link && pathOf(link.getAttribute('href'))) || s.path;
    if (link && pathOf(location.href) !== want && here.indexOf(s.path) !== 0) { try { link.click(); } catch (e) {} }
    var t0 = Date.now();
    (function poll() {
      if (token !== navToken || !root) return;
      var t = findTarget(s.sel);
      if (t) {
        var r = t.getBoundingClientRect(), tall = r.height > window.innerHeight * 0.5;
        try { t.scrollIntoView({ block: tall ? 'start' : 'center', behavior: 'smooth' }); } catch (e) { t.scrollIntoView(); }
        setTimeout(function () { if (token === navToken) cb(t); }, 420);
      } else if (Date.now() - t0 > 6000) cb(null);
      else setTimeout(poll, 140);
    })();
  }

  function go(i) {
    if (i < 0) return;
    if (i >= STEPS.length) { showFinish(); return; }
    root.classList.add('is-spot');
    ensureSpot();
    step = i;
    var s = STEPS[i], token = ++navToken;
    var dots = STEPS.map(function (_, k) { return '<i class="' + (k === i ? 'on' : (k < i ? 'past' : '')) + '"></i>'; }).join('');
    var chs = ['今日', '持股', '主動ETF', '選股', '更多'].map(function (c) {
      var idx = STEPS.map(function (x) { return x.chapter; }).indexOf(c), cur = c === s.chapter, past = idx < i && !cur && idx > -1 && STEPS.map(function (x) { return x.chapter; }).lastIndexOf(c) < i;
      return '<span class="' + (cur ? 'on' : (past ? 'past' : '')) + '">' + c + '</span>';
    }).join('');
    bubble.setAttribute('aria-label', '導覽 ' + (i + 1) + ' / ' + STEPS.length + '：' + s.title);
    bubble.innerHTML =
      '<div class="sb-tour-chapters" aria-hidden="true">' + chs + '</div>' +
      '<div class="sb-tour-bubble-head"><span class="sb-tour-count">' + (i + 1) + ' / ' + STEPS.length + '</span>' +
      '<button type="button" class="sb-tour-skip">跳過導覽</button></div>' +
      '<h3>' + s.title + '</h3><p>' + s.text + '</p>' +
      '<div class="sb-tour-bubble-foot"><div class="sb-tour-progress" aria-hidden="true">' + dots + '</div>' +
      (i > 0 ? '<button type="button" class="sb-tour-btn is-ghost" data-act="prev">上一步</button>' : '') +
      '<button type="button" class="sb-tour-btn is-primary" data-act="next">' + (i === STEPS.length - 1 ? '完成' : '下一步') + '</button></div>' +
      '<span class="sb-tour-arrow" aria-hidden="true"></span>';
    bubble.querySelector('.sb-tour-skip').addEventListener('click', function () { close(false); });
    bubble.querySelector('[data-act="next"]').addEventListener('click', function () { go(step + 1); });
    var prev = bubble.querySelector('[data-act="prev"]');
    if (prev) prev.addEventListener('click', function () { go(step - 1); });
    bubble.classList.remove('is-in'); void bubble.offsetWidth; bubble.classList.add('is-in');
    bubble.querySelector('[data-act="next"]').focus({ preventScroll: true });
    // 換頁中：先把聚光燈收起來，氣泡留在畫面中央
    curTarget = null; spot.style.opacity = '0'; dim.style.clipPath = 'none'; place();
    prepare(s, token, function (t) { curTarget = t; place(); });
  }

  function place() {
    if (!root || step < 0 || !spot) return;
    var t = curTarget && document.contains(curTarget) ? curTarget : null;
    var vw = window.innerWidth, vh = window.innerHeight;
    var bw = Math.min(340, vw - 24);
    bubble.style.width = bw + 'px';
    if (!t) {
      spot.style.opacity = '0';
      dim.style.clipPath = 'none';
      bubble.dataset.side = 'none';
      bubble.style.left = Math.round((vw - bw) / 2) + 'px';
      bubble.style.top = Math.round(vh / 2 - bubble.offsetHeight / 2) + 'px';
      return;
    }
    var r0 = t.getBoundingClientRect(), pad = 6;
    var top0 = Math.max(r0.top, 8), bot0 = Math.min(r0.bottom, vh - 8);
    var r = { left: r0.left, width: r0.width, top: top0, bottom: Math.max(bot0, top0 + 20), height: Math.max(bot0 - top0, 20) };
    spot.style.opacity = '1';
    spot.style.left = (r.left - pad) + 'px';
    spot.style.top = (r.top - pad) + 'px';
    spot.style.width = (r.width + pad * 2) + 'px';
    spot.style.height = (r.height + pad * 2) + 'px';
    dim.style.clipPath = holePath(r.left - pad, r.top - pad, r.width + pad * 2, r.height + pad * 2, 14);
    var bh = bubble.offsetHeight;
    var below = r.bottom + pad + 14 + bh < vh - 8;
    var above = r.top - pad - 14 - bh > 8;
    var side = (r.top > vh / 2 && above) || !below ? 'top' : 'bottom';
    var top = side === 'top' ? r.top - pad - 14 - bh : r.bottom + pad + 14;
    if (!below && !above) { side = 'none'; top = vh - bh - 12; }
    var cx = r.left + r.width / 2;
    var left = Math.max(12, Math.min(vw - bw - 12, cx - bw / 2));
    bubble.dataset.side = side;
    bubble.style.left = Math.round(left) + 'px';
    bubble.style.top = Math.round(Math.max(8, top)) + 'px';
    bubble.style.setProperty('--sb-tour-arrow-x', Math.round(Math.max(18, Math.min(bw - 18, cx - left))) + 'px');
  }

  function showFinish() {
    step = -1;
    root.classList.remove('is-spot');
    if (spot) { spot.remove(); bubble.remove(); dim.remove(); spot = bubble = dim = null; }
    var card = el('div', 'sb-tour-welcome sb-tour-finish');
    card.setAttribute('role', 'dialog');
    card.setAttribute('aria-modal', 'true');
    card.setAttribute('aria-labelledby', 'sb-tour-finish-title');
    card.innerHTML =
      '<div class="sb-tour-art is-done">' + icon('M5 12.5l4.2 4.2L19 7') + '<i></i><i></i><i></i></div>' +
      '<p class="sb-tour-kicker">準備好了</p><h2 id="sb-tour-finish-title">從第一筆持股開始吧</h2>' +
      '<p class="sb-tour-text">記下一筆持股，今日頁就會開始幫你算損益。也可以把台股 BOT 加到手機主畫面，像 App 一樣打開。</p>' +
      '<div class="sb-tour-finish-links">' +
      '<a class="sb-tour-btn is-primary" href="/web/positions" data-app-nav="1">新增第一筆持股 →</a>' +
      '<a class="sb-tour-btn is-ghost" href="/web/install">加到手機主畫面</a></div>' +
      '<button type="button" class="sb-tour-later">之後再說</button>';
    card.querySelectorAll('a').forEach(function (a) { a.addEventListener('click', function () { close(true); }); });
    card.querySelector('.sb-tour-later').addEventListener('click', function () { close(true); });
    root.appendChild(card);
    setTimeout(function () { var a = card.querySelector('a'); if (a) a.focus(); }, 60);
  }

  function start() {
    if (root) return;
    if (!document.querySelector('.app-bottom-nav, .top-nav')) return; // 未登入頁面不顯示
    lastFocus = document.activeElement;
    root = el('div', 'sb-tour');
    root.appendChild(el('div', 'sb-tour-backdrop'));
    root.firstChild.addEventListener('click', function (e) { e.stopPropagation(); });
    document.body.appendChild(root);
    document.documentElement.classList.add('sb-tour-open');
    document.addEventListener('keydown', onKey, true);
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    requestAnimationFrame(function () { root && root.classList.add('is-in'); });
    showWelcome();
  }

  window.StockBotTour = { start: start, reset: function () { try { localStorage.removeItem(DONE_KEY); } catch (e) {} } };

  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-sb-tour-start]');
    if (!b) return;
    e.preventDefault();
    // 「更多」頁的按鈕在主分頁之外，先確保底部導航可見再開始。
    start();
  });

  /* ───── 首頁「新手任務」卡：依本機紀錄打勾 ───── */
  var SEEN_PREFIX = 'sb_seen_';
  function remember(key) { try { localStorage.setItem(SEEN_PREFIX + key, '1'); } catch (e) {} }
  function seen(key) { try { return localStorage.getItem(SEEN_PREFIX + key) === '1'; } catch (e) { return false; } }
  function standalone() {
    return (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || window.navigator.standalone === true;
  }
  function syncQuest() {
    var box = document.querySelector('.sb-quest');
    if (!box) return;
    var state = { tour: done(), position: false, screener: seen('screener'), install: standalone() || seen('install') };
    var n = 0;
    box.querySelectorAll('[data-sb-task]').forEach(function (li) {
      var ok = !!state[li.getAttribute('data-sb-task')];
      li.classList.toggle('is-done', ok);
      var go = li.querySelector('.sb-quest-go');
      if (go && ok && !go.dataset.doneLabel) { go.dataset.doneLabel = '1'; go.textContent = '完成'; }
      if (ok) n++;
    });
    var bar = box.querySelector('[data-sb-quest-bar]');
    if (bar) bar.style.width = (n / 4 * 100) + '%'; // style 屬性變化不觸發 childList
    var count = box.querySelector('[data-sb-quest-done]');
    if (count && count.textContent !== String(n)) count.textContent = n;
  }
  function noteVisit() {
    var p = location.pathname;
    if (p.indexOf('/web/workbench') === 0 || p.indexOf('/web/screener') === 0) remember('screener');
    if (p.indexOf('/web/install') === 0) remember('install');
  }
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a) return;
    var h = a.getAttribute('href') || '';
    if (h.indexOf('/web/workbench') === 0) remember('screener');
    if (h.indexOf('/web/install') === 0) remember('install');
  }, true);
  // 首頁內容是分頁片段替換，不會重新載入整頁；用 MutationObserver 在任務卡出現時同步狀態。
  function watchQuest() {
    var host = document.getElementById('app-page-content') || document.body;
    syncQuest();
    if (window.MutationObserver) {
      var t = 0;
      new MutationObserver(function () {
        clearTimeout(t);
        t = setTimeout(function () { noteVisit(); syncQuest(); }, 60);
      }).observe(host, { childList: true, subtree: true });
    }
  }

  function boot() {
    noteVisit();
    watchQuest();
    if (urlAsks() || (pending() && !done())) setTimeout(start, 450);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
