/* 切頁骨架畫面：只負責外觀，不發請求、不讀帳戶資料。
 *
 * 點底部分頁時，伺服器要 0.5～3 秒才回內容。以前這段時間舊畫面原封不動、
 * 只有頂端一條細線，看起來像沒反應。現在 0.09 秒內換成「目的頁形狀」的
 * 閃光骨架（持股＝總市值卡＋持股列表、產業地圖＝熱力方格…），內容到了再換掉。
 * 載入失敗或取消時，原畫面與捲動位置都還原。
 */
(function () {
  'use strict';
  if (window.StockBotSkeleton) return;
  var SHOW_DELAY = 90, SLOW_AFTER = 4500;
  var pending = null;

  function esc(text) {
    return String(text || '').replace(/[&<>"']/g, function (c) {
      return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
    });
  }
  function b(cls, width) {
    return '<i class="sbk-b ' + (cls || '') + '"' + (width ? ' style="width:' + width + '%"' : '') + '></i>';
  }
  function card(inner, cls) { return '<div class="sbk-card ' + (cls || '') + '">' + inner + '</div>'; }
  function repeat(n, fn) { var out = ''; for (var i = 0; i < n; i++) out += fn(i); return out; }
  var widths = [62, 48, 70, 55, 66, 44, 58, 72];
  function w(i) { return widths[i % widths.length]; }

  function hero() {
    return card(b('', 26) + b('sbk-num') + '<div class="sbk-split">' + b('', 38) + b('', 22) + '</div>', 'sbk-hero');
  }
  function chips(n) { return '<div class="sbk-chips">' + repeat(n, function () { return b('sbk-chip'); }) + '</div>'; }
  function seg() { return '<div class="sbk-seg">' + b() + b() + '</div>'; }
  function tiles(n) {
    return '<div class="sbk-tiles">' + repeat(n, function () { return card(b('sbk-sq') + b('', 70)); }) + '</div>';
  }
  function list(n, lead) {
    return card(repeat(n, function (i) {
      return '<div class="sbk-row">' + b(lead || 'sbk-dot') +
        '<div class="sbk-col">' + b('', w(i)) + b('', Math.round(w(i + 3) / 2)) + '</div>' +
        '<div class="sbk-col sbk-end">' + b('', 64) + b('', 40) + '</div></div>';
    }), 'sbk-list');
  }
  function cards(n) {
    return repeat(n, function (i) {
      return card('<div class="sbk-row">' + b('sbk-sq') + '<div class="sbk-col">' + b('sbk-title', w(i)) + b('', 34) + '</div>' +
        '<div class="sbk-col sbk-end">' + b('', 70) + b('', 46) + '</div></div>');
    });
  }
  function stats3() {
    return card('<div class="sbk-three">' + repeat(3, function () { return '<div class="sbk-col">' + b('', 70) + b('sbk-title', 86) + '</div>'; }) + '</div>');
  }

  var templates = {
    '/web/portfolio': function () {
      return hero() + tiles(4) + stats3() +
        '<div class="sbk-two">' + repeat(2, function () { return card(b('', 50) + b('sbk-num', 70) + b('', 64)); }) + '</div>';
    },
    '/web/positions': function () { return hero() + chips(4) + cards(5); },
    '/web/industry-map': function () {
      return card(b('sbk-title', 58) + b('', 82)) + seg() +
        card(b('sbk-title', 42) + '<div class="sbk-heat">' + repeat(9, function () { return b(); }) + '</div>');
    },
    '/web/notifications': function () { return list(7); },
    '/web/active-etf': function () { return chips(3) + card(b('sbk-title', 46) + b('sbk-num', 40) + b('', 76)) + list(5, 'sbk-sq'); },
    '/web/leaderboard': function () { return chips(4) + card(b('sbk-title', 40) + b('', 70)) + list(7); },
    '/web/workbench': function () { return seg() + chips(5) + b('sbk-search') + cards(4); },
    '/web/compare': function () { return b('sbk-search') + chips(3) + card(repeat(5, function (i) { return '<div class="sbk-split">' + b('', 30) + b('', 22) + b('', 22) + '</div>'; })); },
    '/web/more': function () {
      return repeat(3, function () { return card(b('sbk-title', 30) + '<div class="sbk-tiles">' + repeat(4, function () { return '<div class="sbk-col">' + b('sbk-sq') + b('', 80) + '</div>'; }) + '</div>'); });
    },
    '/web/settings': function () { return repeat(3, function () { return card(b('sbk-title', 36) + b('', 84) + b('', 60)); }); },
    '/web/watchlist': function () { return chips(4) + list(7, 'sbk-sq'); },
    '/web/stock-analysis': function () { return card('<strong class="sbk-name" hidden></strong>' + b('sbk-title', 34) + b('', 26) + b('', 72) + b('', 88)) + list(6); },
    '/web/trades': function () { return stats3() + list(7, 'sbk-sq'); }
  };
  function generic() { return card(b('sbk-title', 44) + b('', 80)) + cards(4); }

  function content() { return document.getElementById('app-page-content'); }

  function show() {
    var host = content();
    if (!pending || !host) return;
    pending.timer = 0;
    var node = document.createElement('div');
    node.className = 'sbk';
    node.dataset.path = pending.path;
    node.innerHTML = '<div class="sbk-hint" role="status" aria-live="polite"><span class="sbk-spin" aria-hidden="true"></span>' +
      '<span data-sbk-text>正在開啟' + esc(pending.title) + '…</span></div>' +
      '<div class="sbk-body" aria-hidden="true">' + (templates[pending.path] || generic)() + '</div>';
    pending.node = node;
    pending.scrollY = window.scrollY || 0;
    var h1 = document.querySelector('.app-header h1');
    if (h1 && pending.title) { pending.oldTitle = h1.textContent; h1.textContent = pending.title; }
    host.prepend(node);
    host.classList.add('sbk-on');
    document.body.classList.add('sbk-showing');
    window.scrollTo({top: 0, behavior: 'instant'});
    document.dispatchEvent(new CustomEvent('stockbot:skeleton', {detail: node}));   // motion-travel.js 把點到的股名放上來
    pending.slow = window.setTimeout(function () {
      var text = node.querySelector('[data-sbk-text]');
      if (text && node.isConnected) text.textContent = '資料較多，仍在讀取' + pending.title + '…';
    }, SLOW_AFTER);
  }

  function hide() {
    var state = pending;
    pending = null;
    if (!state) return;
    window.clearTimeout(state.timer);
    window.clearTimeout(state.slow);
    var host = content();
    // 內容換成新頁時骨架已被一起換掉；還直接掛在內容區下，代表載入失敗或取消，要把原畫面還回來。
    var failed = !!(state.node && host && state.node.parentElement === host);
    document.querySelectorAll('.sbk').forEach(function (node) { node.remove(); });
    if (host) host.classList.remove('sbk-on');
    document.body.classList.remove('sbk-showing');
    if (failed) {
      var h1 = document.querySelector('.app-header h1');
      if (h1 && state.oldTitle != null && h1.textContent === state.title) h1.textContent = state.oldTitle;
      window.scrollTo({top: state.scrollY, behavior: 'instant'});
    }
  }

  document.addEventListener('stockbot:routepending', function (event) {
    hide();
    var detail = event.detail || {};
    var path = detail.path;
    // 同一頁內換篩選（例如產業地圖切檢視）保留原畫面，只有換頁才放骨架。
    if (!path || path === location.pathname || !content()) return;
    var title = String(detail.label || '').replace(/^正在開啟/, '').replace(/…$/, '').trim();
    pending = {path: path, title: title, node: null, timer: 0, slow: 0};
    pending.timer = window.setTimeout(show, SHOW_DELAY);
  });
  document.addEventListener('stockbot:routecomplete', hide);
  window.addEventListener('pagehide', hide);
  window.addEventListener('pageshow', hide);

  window.StockBotSkeleton = {templates: templates, hide: hide};
})();
