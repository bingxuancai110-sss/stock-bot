/*
 * 新手導覽：第一頁（歡迎＋能幫你什麼＋五格地圖）→ 聚光燈 14 步。
 * 新手任務：頂部置頂一條進度圈，點開是 5 件任務，「去做」直接跳到該步，完成會打勾。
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
  var curTarget = null, navToken = 0, taskMode = null;
  function skipIntro() { try { localStorage.setItem('sb_tour_intro_v1', '1'); } catch (e) {} }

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
    if (!taskMode) markDone();
    else { taskMode = null; skipIntro(); }
    clearUrlFlag();
    cancelAnimationFrame(rafId);
    window.removeEventListener('resize', place);
    window.removeEventListener('scroll', place, true);
    document.removeEventListener('keydown', onKey, true);
    var r = root; root = null; step = -1; curTarget = null; navToken++;
    spot = bubble = dim = null; // 這些節點跟著 root 一起移除；下次開始要重建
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
    if (step >= 0 && !taskMode) {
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

  /* ───── 第一頁：歡迎、能幫你什麼、東西放在哪 ───── */
  var HELPS = [
    { icon: 'M3 17l5-5 4 4 8-8M14 8h6v6', title: '看懂大盤與持股', text: '總市值、今天賺賠、有沒有贏大盤' },
    { icon: 'M4 5h16v14H4zM8 9h8M8 13h5', title: '記下買賣，自動算損益', text: '市值、配置比例、走勢都幫你整理' },
    { icon: 'M10.8 18a7.2 7.2 0 1 1 0-14.4 7.2 7.2 0 0 1 0 14.4zM16 16l5 5', title: '找線索', text: '選股分數、主動 ETF 經理人動向' }
  ];
  function showWelcome() {
    var dialog = el('div', 'sb-tour-welcome sb-intro');
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-labelledby', 'sb-tour-welcome-title');
    dialog.innerHTML =
      '<button type="button" class="sb-tour-x" aria-label="關閉導覽"><span aria-hidden="true">×</span></button>' +
      '<header class="sb-intro-hero"><p>歡迎加入</p><h2 id="sb-tour-welcome-title">台股 BOT<br>你的投資工作台</h2>' +
      '<span>先花 1 分鐘看看它能幫你做什麼、東西都放在哪。</span></header>' +
      '<div class="sb-intro-body"><h3>它能幫你</h3><ul class="sb-intro-helps">' +
      HELPS.map(function (h) { return '<li><i>' + icon(h.icon) + '</i><div><b>' + h.title + '</b><small>' + h.text + '</small></div></li>'; }).join('') +
      '</ul><h3>東西都在最下面這 5 格</h3><div class="sb-intro-tabs">' +
      ['今日', '持股', '主動ETF', '選股', '更多'].map(function (t) { return '<span>' + t + '</span>'; }).join('') +
      '</div><p class="sb-intro-note">導覽會帶你一格一格走，每步都可以跳過。</p></div>' +
      '<div class="sb-intro-actions"><button type="button" class="sb-tour-btn is-primary" data-act="go">開始導覽（約 1 分鐘）</button>' +
      '<button type="button" class="sb-tour-btn is-ghost" data-act="later">我自己先逛逛</button>' +
      '<p>之後隨時能從頂端的「新手任務」回來</p></div>';
    dialog.querySelector('.sb-tour-x').addEventListener('click', function () { close(false); });
    dialog.querySelector('[data-act="later"]').addEventListener('click', function () { close(false); });
    dialog.querySelector('[data-act="go"]').addEventListener('click', function () {
      dialog.classList.add('is-leaving');
      setTimeout(function () { dialog.remove(); go(0); }, 180);
    });
    root.appendChild(dialog);
    warmAll();
    setTimeout(function () { var b = dialog.querySelector('[data-act="go"]'); if (b) b.focus(); }, 60);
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
  function navLink(page) {
    return document.querySelector('.app-bottom-nav a[data-app-nav-key="' + page + '"], .top-nav a[data-app-nav-key="' + page + '"]');
  }
  function onPage(s) {
    var link = navLink(s.page), here = location.pathname.replace(/\/$/, '');
    var want = (link && pathOf(link.getAttribute('href'))) || s.path;
    return !link || pathOf(location.href) === want || here.indexOf(s.path) === 0;
  }
  // 背景先抓好某一頁（伺服器慢時，切過去就不用等）。
  function prefetch(page) {
    var link = navLink(page);
    if (!link || !window.stockBotPrefetchPage) return Promise.resolve(false);
    return window.stockBotPrefetchPage(link.href);
  }
  // 新手看第一頁時，依導覽順序把各分頁一頁一頁先抓好（一次一頁，不擠伺服器）。
  function warmAll() {
    var pages = [];
    STEPS.forEach(function (x) { if (pages.indexOf(x.page) < 0 && !onPage(x)) pages.push(x.page); });
    pages.reduce(function (chain, page) { return chain.then(function () { return root ? prefetch(page) : false; }); }, Promise.resolve());
  }
  function pageBusy() {
    var c = document.getElementById('app-page-content');
    return !!c && (c.getAttribute('aria-busy') === 'true' || !!c.querySelector('#loading:not(.is-complete)'));
  }
  // 先把該頁抓好再切過去，等頁面真的載完、元件出現（最多 25 秒），再捲到畫面中央。
  function prepare(s, token, cb) {
    var switching = !onPage(s);
    if (switching) {
      prefetch(s.page).then(function () {
        if (token !== navToken || !root) return;
        var link = navLink(s.page);
        if (link && !onPage(s)) { try { link.click(); } catch (e) {} }
        poll();
      });
    } else poll();
    var t0 = Date.now(), settledAt = 0;
    function poll() {
      if (token !== navToken || !root) return;
      var settled = !pageBusy() && onPage(s);
      if (settled && !settledAt) settledAt = Date.now();
      if (!settled) settledAt = 0;
      var t = settled ? findTarget(s.sel) : null;
      // 頁面已載完但這個元件不存在（例如還沒有持股）：再等 1.2 秒就直接顯示說明，不白等。
      if (!t && settledAt && Date.now() - settledAt > 1200) { cb(null); return; }
      if (t) {
        var r = t.getBoundingClientRect(), tall = r.height > window.innerHeight * 0.5;
        try { t.scrollIntoView({ block: tall ? 'start' : 'center', behavior: 'smooth' }); } catch (e) { t.scrollIntoView(); }
        setTimeout(function () { if (token === navToken) cb(t); }, switching ? 480 : 380);
      } else if (Date.now() - t0 > 25000) cb(null);
      else setTimeout(poll, 140);
    }
  }
  // 頁面還在載入時，說明先不出來，只顯示「正在打開…」。
  function waiting(s) {
    bubble.classList.add('is-waiting');
    var w = bubble.querySelector('.sb-tour-wait');
    if (!w) {
      w = el('p', 'sb-tour-wait');
      var head = bubble.querySelector('.sb-tour-bubble-head');
      bubble.insertBefore(w, head ? head.nextSibling : bubble.firstChild);
    }
    w.innerHTML = '<i aria-hidden="true"></i>正在打開「' + s.chapter + '」…';
  }
  function ready(t) {
    bubble.classList.remove('is-waiting');
    curTarget = t; place();
    var next = taskMode ? null : STEPS[step + 1];
    if (next && next.page !== STEPS[step].page) prefetch(next.page);
    var b = bubble.querySelector('[data-act="next"],[data-act="do"]');
    if (b) b.focus({ preventScroll: true });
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
    if (taskMode) {
      var tk = taskMode, n = TASKS.indexOf(tk) + 1;
      bubble.setAttribute('aria-label', '任務 ' + n + ' / ' + TASKS.length + '：' + tk.title);
      bubble.innerHTML =
        '<span class="sb-task-chip">任務 ' + n + ' / ' + TASKS.length + '</span>' +
        '<h3>' + tk.title + '</h3><p>' + tk.hint + '</p>' +
        '<div class="sb-tour-bubble-foot is-task"><span>不想現在做？</span>' +
        '<button type="button" class="sb-tour-btn is-ghost" data-act="later">稍後</button>' +
        '<button type="button" class="sb-tour-btn is-primary" data-act="do">' + tk.cta + '</button></div>' +
        '<span class="sb-tour-arrow" aria-hidden="true"></span>';
      bubble.querySelector('[data-act="later"]').addEventListener('click', function () { close(false); });
      bubble.querySelector('[data-act="do"]').addEventListener('click', function () {
        var t = curTarget; close(false);
        if (tk.id === 'position' && t) { try { (t.matches('a,button') ? t : (t.querySelector('a,button') || t)).click(); } catch (e) {} }
        else remember(tk.id);
        setTimeout(syncQuest, 80);
      });
      bubble.classList.remove('is-in'); void bubble.offsetWidth; bubble.classList.add('is-in');
      curTarget = null; spot.style.opacity = '0'; dim.style.clipPath = 'none';
      if (!onPage(s) || !findTarget(s.sel)) waiting(s);
      place();
      prepare(s, token, ready);
      return;
    }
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
    // 換頁中：先把聚光燈收起來，氣泡留在畫面中央只顯示「正在打開…」
    curTarget = null; spot.style.opacity = '0'; dim.style.clipPath = 'none';
    if (!onPage(s) || !findTarget(s.sel)) waiting(s);
    place();
    prepare(s, token, ready);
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
    remember('tour');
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

  function start(task) {
    if (root) return;
    hideSheet();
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
    syncPill();
    if (task) { taskMode = task; go(task.step); }
    else showWelcome();
  }

  window.StockBotTour = { start: function () { start(); }, reset: function () {
    try { ['sb_tour_done_v1', 'sb_quest_hidden_v1', 'sb_quest_state_v1'].forEach(function (k) { localStorage.removeItem(k); }); } catch (e) {}
  } };

  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-sb-tour-start]');
    if (!b) return;
    e.preventDefault();
    start();
  });

  /* ───── 新手任務：首頁任務卡 + 頂部置頂進度圈 ───── */
  var SEEN_PREFIX = 'sb_seen_', ON_KEY = 'sb_quest_on_v1', HIDE_KEY = 'sb_quest_hidden_v1', STATE_KEY = 'sb_quest_state_v1';
  // step = 「去做」要跳到導覽的哪一步（STEPS 的索引）；tour 直接開整段導覽，install 直接開安裝頁。
  var TASKS = [
    { id: 'tour', title: '看新手導覽', sub: '14 步認識每個分頁' },
    { id: 'position', title: '新增第一筆持股', sub: '記一筆交易，損益才會開始算', step: 6, cta: '我來新增',
      hint: '按右下的 ＋ 記錄買賣。只記錄在你的組合，不會送出任何券商委託。記完這一筆，任務就自動打勾。' },
    { id: 'screener', title: '逛一次選股', sub: '點一檔看上榜理由', step: 11, cta: '知道了',
      hint: '左邊是分數，下面的小標籤是為什麼上榜。點一列可以看完整分析。' },
    { id: 'etf', title: '看主動 ETF 雷達', sub: '經理人今天加碼／減碼', step: 9, cta: '知道了',
      hint: '主動式 ETF 今天整體漲跌、經理人加碼與減碼的檔數，比例條一眼看出來。' },
    { id: 'install', title: '加到手機主畫面', sub: '像 App 一樣一點就開', href: '/web/install' }
  ];
  function remember(key) { try { localStorage.setItem(SEEN_PREFIX + key, '1'); } catch (e) {} }
  function seen(key) { try { return localStorage.getItem(SEEN_PREFIX + key) === '1'; } catch (e) { return false; } }
  function flag(key) { try { return localStorage.getItem(key) === '1'; } catch (e) { return false; } }
  function setFlag(key) { try { localStorage.setItem(key, '1'); } catch (e) {} }
  function standalone() {
    return (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || window.navigator.standalone === true;
  }
  function taskState() {
    return { tour: seen('tour'), position: seen('position'), screener: seen('screener'), etf: seen('etf'), install: standalone() || seen('install') };
  }
  function doneCount(state) { return TASKS.filter(function (t) { return state[t.id]; }).length; }

  function syncQuest() {
    var state = taskState();
    var box = document.querySelector('.sb-quest');
    if (box) {
      var n = 0, total = 0;
      box.querySelectorAll('[data-sb-task]').forEach(function (li) {
        var ok = !!state[li.getAttribute('data-sb-task')];
        li.classList.toggle('is-done', ok);
        var go = li.querySelector('.sb-quest-go');
        if (go && ok && !go.dataset.doneLabel) { go.dataset.doneLabel = '1'; go.textContent = '完成'; }
        total++; if (ok) n++;
      });
      var bar = box.querySelector('[data-sb-quest-bar]');
      if (bar) bar.style.width = (n / Math.max(1, total) * 100) + '%';
      var count = box.querySelector('[data-sb-quest-done]');
      if (count && count.textContent !== String(n)) count.textContent = n;
    }
    announce(state);
    syncPill(state);
    syncSheet(state);
  }

  // 任務從沒完成變完成：跳一個小提示。
  function announce(state) {
    var before = {};
    try { before = JSON.parse(localStorage.getItem(STATE_KEY) || 'null') || null; } catch (e) { before = null; }
    try { localStorage.setItem(STATE_KEY, JSON.stringify(state)); } catch (e) {}
    if (!before || !flag(ON_KEY)) return;
    TASKS.forEach(function (t) { if (state[t.id] && !before[t.id]) toast('完成「' + t.title + '」'); });
  }
  var toastEl = null, toastTimer = 0;
  function toast(text) {
    if (!toastEl) { toastEl = el('div', 'sb-qtoast'); toastEl.setAttribute('role', 'status'); document.body.appendChild(toastEl); }
    toastEl.innerHTML = icon('M5 12.5l4.2 4.2L19 7') + '<span></span>';
    toastEl.querySelector('span').textContent = text;
    toastEl.classList.remove('is-in'); void toastEl.offsetWidth; toastEl.classList.add('is-in');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove('is-in'); }, 2600);
  }

  function ring(n, total, size) {
    var r = size / 2 - 3, c = 2 * Math.PI * r, part = c * n / total;
    return '<svg class="sb-qring" viewBox="0 0 ' + size + ' ' + size + '" aria-hidden="true">' +
      '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '"/>' +
      (n > 0 ? '<circle class="on" cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" stroke-dasharray="' + part.toFixed(1) + ' ' + c.toFixed(1) + '"/>' : '') + '</svg>' +
      '<b>' + n + '/' + total + '</b>';
  }
  function pillWanted(state) {
    if (!flag(ON_KEY) || flag(HIDE_KEY) || root) return false;
    if (doneCount(state) >= TASKS.length) return false;
    return /^\/web\/(portfolio|positions|active-etf|workbench|more)\/?$/.test(location.pathname);
  }
  function syncPill(state) {
    state = state || taskState();
    var host = document.getElementById('app-page-content');
    var pill = document.querySelector('.sb-qpill');
    // 空持股的今日頁本身就是任務卡，不再重複放一條。
    if (!host || !pillWanted(state) || host.querySelector('.sb-quest')) { if (pill) pill.remove(); return; }
    var n = doneCount(state), next = TASKS.filter(function (t) { return !state[t.id]; })[0];
    if (!pill || pill.parentNode !== host) {
      if (pill) pill.remove();
      // 用 div 而不是 button：各頁 layer 裡有大範圍的 button !important 樣式，會蓋掉這條。
      pill = el('div', 'sb-qpill');
      pill.setAttribute('role', 'button');
      pill.tabIndex = 0;
      pill.addEventListener('click', showSheet);
      pill.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); showSheet(); } });
      host.insertBefore(pill, host.firstChild);
    }
    var html = '<span class="sb-qpill-ring">' + ring(n, TASKS.length, 40) + '</span>' +
      '<span class="sb-qpill-text"><b>新手任務</b><small>下一步：' + next.title + '</small></span>' +
      '<svg class="sb-qpill-go" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>';
    if (pill.dataset.html !== html) { pill.innerHTML = html; pill.dataset.html = html; }
    pill.setAttribute('aria-label', '新手任務，已完成 ' + n + ' / ' + TASKS.length + '，下一步：' + next.title);
  }

  /* 任務清單（底部抽屜） */
  var sheet = null;
  function showSheet() {
    if (sheet) return;
    sheet = el('div', 'sb-qsheet');
    sheet.innerHTML = '<div class="sb-qsheet-dim"></div><section class="sb-qsheet-card" role="dialog" aria-modal="true" aria-labelledby="sb-qsheet-title">' +
      '<i class="sb-qsheet-grip" aria-hidden="true"></i><header><span class="sb-qsheet-ring"></span><div><h2 id="sb-qsheet-title">新手任務</h2>' +
      '<p>完成 5 件事就上手，點「去做」會直接帶你過去</p></div></header><ol></ol>' +
      '<footer><span>全部完成後這裡會自動收起</span><button type="button" data-act="hide">先不要顯示</button></footer></section>';
    sheet.querySelector('.sb-qsheet-dim').addEventListener('click', hideSheet);
    sheet.querySelector('[data-act="hide"]').addEventListener('click', function () { setFlag(HIDE_KEY); hideSheet(); syncPill(); });
    sheet.addEventListener('keydown', function (e) { if (e.key === 'Escape') hideSheet(); });
    sheet.querySelector('ol').addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('[data-task]');
      if (!b) return;
      var t = TASKS.filter(function (x) { return x.id === b.getAttribute('data-task'); })[0];
      hideSheet();
      if (!t) return;
      if (t.id === 'tour') { setTimeout(function () { start(); }, 120); return; }
      if (t.href) { remember(t.id); location.href = t.href; return; }
      setTimeout(function () { start(t); }, 120);
    });
    document.body.appendChild(sheet);
    syncSheet();
    requestAnimationFrame(function () { sheet && sheet.classList.add('is-in'); });
    setTimeout(function () { var f = sheet && sheet.querySelector('[data-task]'); if (f) f.focus(); }, 80);
  }
  function hideSheet() {
    if (!sheet) return;
    var s0 = sheet; sheet = null;
    s0.classList.remove('is-in');
    setTimeout(function () { s0.remove(); }, 240);
  }
  function syncSheet(state) {
    if (!sheet) return;
    state = state || taskState();
    sheet.querySelector('.sb-qsheet-ring').innerHTML = ring(doneCount(state), TASKS.length, 52);
    sheet.querySelector('ol').innerHTML = TASKS.map(function (t) {
      var ok = !!state[t.id];
      return '<li class="' + (ok ? 'is-done' : '') + '"><span class="sb-qcheck" aria-hidden="true">' + (ok ? icon('M5 12.5l4.2 4.2L19 7') : '') + '</span>' +
        '<div><b>' + t.title + '</b><small>' + t.sub + '</small></div>' +
        (ok ? '<em>完成</em>' : '<button type="button" data-task="' + t.id + '">去做</button>') + '</li>';
    }).join('');
  }

  function noteVisit() {
    var p = location.pathname, host = document.getElementById('app-page-content');
    if (p.indexOf('/web/workbench') === 0 || p.indexOf('/web/screener') === 0) remember('screener');
    if (p.indexOf('/web/active-etf') === 0 && !/[?&]view=/.test(location.search)) remember('etf');
    if (p.indexOf('/web/install') === 0) remember('install');
    // 有持股就算完成「新增第一筆持股」：持股清單有任何一檔，或今日頁不是空持股的任務卡。
    if (host && (host.querySelector('[data-position-code]') || (p.indexOf('/web/portfolio') === 0 && host.querySelector('#hv2')))) remember('position');
    // 空持股（任務卡）或新註冊：打開頂部的新手任務。
    if (host && host.querySelector('.sb-quest')) setFlag(ON_KEY);
  }
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a) return;
    var h = a.getAttribute('href') || '';
    if (h.indexOf('/web/workbench') === 0) remember('screener');
    if (h.indexOf('/web/install') === 0) remember('install');
  }, true);
  // 頁面內容是片段替換，不會重新載入整頁；用 MutationObserver 在內容換了之後同步狀態。
  function watchQuest() {
    var host = document.getElementById('app-page-content') || document.body;
    noteVisit(); syncQuest();
    if (window.MutationObserver) {
      var t = 0;
      new MutationObserver(function () {
        clearTimeout(t);
        t = setTimeout(function () { noteVisit(); syncQuest(); }, 80);
      }).observe(host, { childList: true, subtree: true });
    }
  }

  function boot() {
    if (pending() || urlAsks()) setFlag(ON_KEY);
    watchQuest();
    if (urlAsks() || (pending() && !done())) setTimeout(function () { start(); }, 450);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
