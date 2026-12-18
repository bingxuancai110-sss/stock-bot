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

  var STEPS = [
    { key: 'portfolio', title: '今日', text: '每天打開先看這裡：大盤狀況、你的持股今天漲跌，以及今天值得注意的事。' },
    { key: 'positions', title: '持股', text: '在這裡新增第一筆持股。之後每次買賣都記一下，損益和配置會自動更新。' },
    { key: 'screener', title: '選股', text: '選股工作台：用分數、籌碼與技術條件找標的，點任何一列就能看詳細理由。' },
    { key: 'active_etf', title: '主動 ETF', text: '追蹤主動式 ETF 每天加碼、減碼了哪些股票，也能反查某檔股票被哪些 ETF 持有。' },
    { key: 'more', title: '更多', text: '排行榜、交易紀錄、換網站風格、加到手機主畫面都在這裡。想重看導覽也是從這裡。' }
  ];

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
  function availableSteps() {
    // 導覽只介紹畫面上真的有的分頁（例如 5 格導航時沒有「個股比較」，這裡本來就沒列）。
    return STEPS.filter(function (s) { return !!targetFor(s.key); });
  }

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

  function go(i) {
    var steps = availableSteps();
    if (i < 0) return;
    if (i >= steps.length) { showFinish(); return; }
    root.classList.add('is-spot');
    ensureSpot();
    step = i;
    var s = steps[i];
    var dots = steps.map(function (_, k) { return '<i class="' + (k === i ? 'on' : (k < i ? 'past' : '')) + '"></i>'; }).join('');
    bubble.setAttribute('aria-label', '導覽 ' + (i + 1) + ' / ' + steps.length + '：' + s.title);
    bubble.innerHTML =
      '<div class="sb-tour-bubble-head"><span class="sb-tour-count">' + (i + 1) + ' / ' + steps.length + '</span>' +
      '<button type="button" class="sb-tour-skip">跳過</button></div>' +
      '<h3>' + s.title + '</h3><p>' + s.text + '</p>' +
      '<div class="sb-tour-bubble-foot"><div class="sb-tour-progress" aria-hidden="true">' + dots + '</div>' +
      (i > 0 ? '<button type="button" class="sb-tour-btn is-ghost" data-act="prev">上一步</button>' : '') +
      '<button type="button" class="sb-tour-btn is-primary" data-act="next">' + (i === steps.length - 1 ? '完成' : '下一步') + '</button></div>' +
      '<span class="sb-tour-arrow" aria-hidden="true"></span>';
    bubble.querySelector('.sb-tour-skip').addEventListener('click', function () { close(false); });
    bubble.querySelector('[data-act="next"]').addEventListener('click', function () { go(step + 1); });
    var prev = bubble.querySelector('[data-act="prev"]');
    if (prev) prev.addEventListener('click', function () { go(step - 1); });
    bubble.classList.remove('is-in'); void bubble.offsetWidth; bubble.classList.add('is-in');
    place();
    bubble.querySelector('[data-act="next"]').focus({ preventScroll: true });
  }

  function place() {
    if (!root || step < 0 || !spot) return;
    var steps = availableSteps();
    var s = steps[step];
    var t = s && targetFor(s.key);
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
    var r = t.getBoundingClientRect(), pad = 6;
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
