/*
 * 全站共用的手感。
 * 1. 確認面板：表單加 data-confirm="說明"，送出前先從下面滑出面板問一次，不跳系統的灰色對話框。
 *    data-confirm-title 是標題、data-confirm-ok 是按鈕文字；data-confirm-danger 讓按鈕變紅色。
 * 2. 返回手勢：有面板開著時，返回（iPhone 從左緣右滑）只關面板，不換頁。
 * 3. 長按股票列：跳快捷選單。
 * 4. 左右滑：換到隔壁分頁，新的分頁列加進 SWIPES。
 * 5. 個股搜尋：邊打邊出建議，下面列最近看過的。
 */
(function () {
  'use strict';
  if (window.StockBotConfirm) return;
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  function esc(text) { var box = document.createElement('i'); box.textContent = text == null ? '' : text; return box.innerHTML.replace(/"/g, '&quot;'); }
  function link(path) {   // LINE 內建瀏覽器靠網址上的 t 認人
    var key = new URLSearchParams(location.search).get('t');
    return key ? path + (path.indexOf('?') < 0 ? '?' : '&') + 't=' + encodeURIComponent(key) : path;
  }
  function shut(box) { if (window.StockBotMotion) window.StockBotMotion.close(box); else box.close(); }
  function sheet(html, name) {
    var box = document.createElement('dialog');
    box.className = 'tf-sheet';
    box.setAttribute('aria-label', name);
    box.innerHTML = '<div class="tf-grab" aria-hidden="true"></div>' + html;
    document.body.appendChild(box);
    if (window.StockBotMotion) window.StockBotMotion.attach(box, box.firstElementChild);
    box.addEventListener('click', function (event) {
      if (event.target !== box) return;
      var r = box.getBoundingClientRect();
      if (event.clientY < r.top || event.clientX < r.left || event.clientX > r.right) shut(box);
    });
    box.addEventListener('close', function () { setTimeout(function () { box.remove(); }, 0); });
    box.showModal();
    return box;
  }

  /* ---------- 1. 確認面板 ---------- */
  function ask(options) {
    return new Promise(function (resolve) {
      var answer = false;
      var box = sheet('<h3>' + esc(options.title || '確定嗎？') + '</h3><p>' + esc(options.text) + '</p><div class="tf-do"><button type="button" class="tf-no" autofocus>取消</button><button type="button" class="tf-ok' +
        (options.danger ? ' is-danger' : '') + '">' + esc(options.ok || '確定') + '</button></div>', options.title || '確認');
      box.querySelector('.tf-no').addEventListener('click', function () { shut(box); });
      box.querySelector('.tf-ok').addEventListener('click', function () { if (answer) return; answer = true; shut(box); });
      box.addEventListener('close', function () { resolve(answer); });
    });
  }
  window.StockBotConfirm = ask;
  var passed = null;
  window.addEventListener('submit', function (event) {
    var form = event.target;
    if (!form.matches || !form.matches('form[data-confirm]')) return;
    if (passed === form) { passed = null; return; }
    event.preventDefault(); event.stopImmediatePropagation();
    if (form.dataset.asking) return;
    form.dataset.asking = '1';
    var button = event.submitter;
    ask({ title: form.dataset.confirmTitle, text: form.dataset.confirm, ok: form.dataset.confirmOk, danger: 'confirmDanger' in form.dataset }).then(function (yes) {
      delete form.dataset.asking;
      if (!yes || !form.isConnected) return;
      passed = form;
      form.requestSubmit(button && button.isConnected ? button : undefined);
      passed = null;
    });
  }, true);

  /* ---------- 2. 返回手勢先關面板 ----------
     面板打開時在瀏覽紀錄多放一格 (網址不變)；返回退掉的就是這一格。
     面板用別的方式關掉時先留著那一格，之後返回時再一次跳過，不在關閉當下動瀏覽紀錄，免得和換頁撞在一起。 */
  var push = history.pushState, swap = history.replaceState, open = [], here = location.href;
  function held() { return !!(history.state && history.state.sbSheet); }
  var extra = held();
  function hold() {
    if (extra) return;
    extra = true;
    push.call(history, Object.assign({}, history.state, { sbSheet: true }), '', location.href);
  }
  // 還有面板沒關：走回剛剛那一格。不另外新增，瀏覽器會把沒經過手指就新增的紀錄跳過。
  var again = false;
  function regain() { again = extra = true; history.forward(); }
  history.pushState = function () {
    // 從面板裡換頁：用新頁蓋掉多放的那一格。
    var done = (extra ? swap : push).apply(history, arguments);
    extra = held(); here = location.href;
    return done;
  };
  history.replaceState = function () { var done = swap.apply(history, arguments); extra = held(); here = location.href; return done; };
  // 選股台的內頁 (#wb-drawer) 不是 dialog，靠 class 開關。
  function up(box) { return box.tagName === 'DIALOG' ? box.open && box.matches(':modal') && !box.dataset.closing : box.id === 'wb-drawer' && box.classList.contains('open'); }
  function shown() { open = open.filter(function (box) { return box.isConnected && up(box); }); return open; }
  new MutationObserver(function (records) {
    records.forEach(function (record) {
      var box = record.target;
      if (!up(box) || open.indexOf(box) >= 0) return;
      open.push(box); hold();
    });
    shown();
  }).observe(document.documentElement, { subtree: true, attributes: true, attributeFilter: ['open', 'aria-hidden'] });
  // page_shell.py 的 popstate 先來問：回傳 true 表示這次返回已經處理完，不要換頁。
  window.StockBotSheetBack = function (event) {
    if (again) { again = false; extra = held(); return true; }
    var had = extra, same = location.href === here;
    extra = !!(event.state && event.state.sbSheet); here = location.href;
    if (!same || had === extra) return false;
    if (extra) return true;                      // 往前走回多放的那一格，畫面不用變
    var top = shown().slice(-1)[0];
    if (!top) { history.back(); return true; }   // 面板早就關了，直接退到上一頁
    var saving = top.querySelector('.position-submit-progress-backdrop'), asking = top.querySelector('.position-confirm-cancel');
    if (saving) { regain(); return true; }          // 正在存檔，不要關
    if (asking) { asking.click(); regain(); return true; }
    if (top.id === 'wb-drawer') top.querySelector('#wb-back').click();
    else if (top.dispatchEvent(new Event('cancel', { cancelable: true }))) shut(top);
    if (shown().length) regain();
    return true;
  };

  /* ---------- 3. 長按股票列 ---------- */
  var ICON = {
    chart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19h16M7 15l4-5 3 3 5-7"/></svg>',
    star: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 4 2.5 5.1 5.6.8-4 4 .9 5.6-5-2.7-5 2.7.9-5.6-4-4 5.6-.8z"/></svg>',
    bell: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-2 7-2 9h16c0-2-2-2-2-9M10 21h4"/></svg>',
    copy: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>'
  };
  var CODE = /^\d{4,6}[A-Z]?$/;
  function stockOf(path) {
    for (var i = 0; i < path.length && path[i].nodeType === 1; i++) {
      var node = path[i], code = '';
      if (node.matches('dialog,input,textarea,select,[data-scrub],.app-bottom-nav,.app-header')) return null;
      if (node.matches('a[href*="/web/stock-analysis"]')) code = new URL(node.href).searchParams.get('code');
      else if (node.matches('summary.p4-row')) code = node.closest('[data-position-code]') && node.closest('[data-position-code]').dataset.positionCode;
      else if (node.matches('.hv2-hold-trigger')) code = node.closest('[data-code]') && node.closest('[data-code]').dataset.code;
      else if (node.matches('.row[data-c]')) code = node.dataset.c;
      if (code && CODE.test(code)) return { node: node, code: code };
    }
    return null;
  }
  var press = null, mute = false;
  function letGo() {
    if (!press) return;
    clearTimeout(press.timer); clearTimeout(press.sink);
    press.node.classList.remove('tf-held');
    press = null;
  }
  document.addEventListener('pointerdown', function (event) {
    mute = false; letGo();
    if (event.pointerType === 'mouse' || !event.isPrimary) return;
    var hit = stockOf(event.composedPath());
    if (!hit) return;
    // 關掉 iPhone 長按連結的預覽和選字，才輪得到這裡。
    hit.node.style.webkitTouchCallout = 'none'; hit.node.style.webkitUserSelect = hit.node.style.userSelect = 'none';
    var mine = press = { node: hit.node, code: hit.code, x: event.clientX, y: event.clientY };
    mine.sink = setTimeout(function () { mine.node.classList.add('tf-held'); }, 140);
    mine.timer = setTimeout(function () {
      if (press !== mine) return;
      letGo(); mute = true;
      if (window.StockBotHaptics && window.StockBotHaptics.tick) window.StockBotHaptics.tick();
      menu(mine.code);
    }, 480);
  }, { capture: true, passive: true });
  document.addEventListener('pointermove', function (event) { if (press && Math.hypot(event.clientX - press.x, event.clientY - press.y) > 9) letGo(); }, { capture: true, passive: true });
  ['pointerup', 'pointercancel'].forEach(function (name) { document.addEventListener(name, letGo, { capture: true, passive: true }); });
  window.addEventListener('scroll', letGo, { passive: true });
  document.addEventListener('contextmenu', function (event) { if (press || mute) event.preventDefault(); }, true);
  // 長按放手後補來的那一下點擊不算。
  window.addEventListener('click', function (event) { if (mute && event.isTrusted) { event.preventDefault(); event.stopImmediatePropagation(); } }, true);

  function say(text, state) { if (window.StockBotUI) window.StockBotUI.notify(text, state || 'success'); }
  function menu(code) {
    var url = '/web/stock-analysis?code=' + encodeURIComponent(code);
    var box = sheet('<h3><span data-tf-name>' + esc(code) + '</span><small data-tf-code></small></h3><div class="tf-menu">' +
      '<a href="' + link(url) + '" data-tf-go>' + ICON.chart + '看個股概況</a>' +
      '<button type="button" data-tf-watch hidden>' + ICON.star + '<span></span></button>' +
      '<a href="' + link(url + '&tab=tech&alert=new') + '" data-tf-go>' + ICON.bell + '設到價提醒</a>' +
      '<button type="button" data-tf-copy>' + ICON.copy + '複製代號</button></div>', code + ' 快捷選單');
    var star = box.querySelector('[data-tf-watch]'), state = null;
    function paint() { star.hidden = false; star.querySelector('span').textContent = state.watching ? '從自選股移除' : '加入自選股'; }
    fetch(link('/web/api/stock-menu?code=' + encodeURIComponent(code)), { credentials: 'same-origin', cache: 'no-store' }).then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (data) {
      if (!data.ok || !box.isConnected) return;
      state = data;
      if (data.name && data.name !== code) { box.querySelector('[data-tf-name]').textContent = data.name; box.querySelector('[data-tf-code]').textContent = code; }
      if (data.csrf) paint();
    }).catch(function () { /* 讀不到就只少「自選股」那一項 */ });
    box.addEventListener('click', function (event) {
      var go = event.target.closest('[data-tf-go]');
      if (go) {
        event.preventDefault();
        var href = go.getAttribute('href');
        box.close();
        // 借一個站內連結換頁，走原本的換頁流程。
        var jump = document.createElement('a');
        jump.href = href; jump.dataset.appNav = '1'; jump.hidden = true;
        (document.getElementById('app-page-content') || document.body).appendChild(jump); jump.click(); jump.remove();
      } else if (event.target.closest('[data-tf-copy]')) {
        (navigator.clipboard ? navigator.clipboard.writeText(code) : Promise.reject()).then(function () { say('已複製 ' + code); }, function () { say('複製沒有成功，代號是 ' + code, 'error'); });
        shut(box);
      } else if (event.target.closest('[data-tf-watch]') && state && !star.disabled) {
        star.disabled = true;
        var body = new URLSearchParams({ csrf_token: state.csrf, code: code, watching: state.watching ? '0' : '1' });
        fetch(link('/web/api/stock-menu'), { method: 'POST', credentials: 'same-origin', body: body }).then(function (r) { return r.json(); }).then(function (data) {
          if (!data.ok) throw 0;
          document.dispatchEvent(new CustomEvent('stockbot:watchchanged', { detail: data }));
          if (location.pathname === '/web/stocks' && window.StockBotRefreshPage) window.StockBotRefreshPage();
          say((data.name || code) + (data.watching ? ' 已加入自選股' : ' 已從自選股移除'));
          shut(box);
        }).catch(function () { star.disabled = false; star.querySelector('span').textContent = '沒有存成功，再按一次'; });
      }
    });
  }

  /* ---------- 4. 左右滑換分頁 ---------- */
  function lit(tab) { return tab.matches('.on,.active,.is-active,[aria-selected="true"],[aria-current]:not([aria-current="false"])'); }
  var SWIPES = [
    { area: '#portfolio-v2 .p2-holdings,#portfolio-v2 [data-p2-panel]', tabs: '#portfolio-v2 .p3-tabs > button', panes: '#portfolio-v2 [data-p2-panel]', on: function (tab) { return tab.getAttribute('aria-selected') === 'true'; } },
    { area: '.sk-wrap', tabs: '.sk-tabs label', panes: '.sk-panel', on: function (tab) { return tab.control && tab.control.checked; } },
    { area: '#stockbot-workbench', tabs: '#wb-tabs button', panes: '#wb-table', on: lit },
    { area: '#leaderboard-page', tabs: '#rankTabs button', panes: '#leaderboard-page > :not(header)', on: lit },
    { area: '#industry-map', tabs: '.im-primary-tabs a', panes: '#industry-map [data-im-active-panel]', on: lit },
    { area: '.etf-subnav-on #app-page-content', tabs: '.etf-subnav.is-active :is(a,button)', panes: '#app-page-content > #content', on: lit }
  ];
  // 上下捲動完全交給手機 (touch-feel.css 的 touch-action: pan-y)，這裡只看不攔，
  // 頁面正忙著更新股價時手指也不會卡住。
  // 這些地方的左右滑是拿來看圖、捲橫向內容或打字的。
  var BUSY = 'dialog,.wb-drawer,[data-rank-chart],.rank-chart-panel svg,[data-im-history],[data-im-rotation] svg,svg.ui-chart-tracking,.wb-tabs,.rank-tabs,.im-primary-tabs,.im-rail,[data-scrub],[data-no-swipe],canvas,input:not(.hx-cover),textarea,select,[role="slider"],[role="tablist"],.sk-tabs';
  var drag = null;
  function sideways(node, stop) {
    for (; node && node !== stop; node = node.parentElement) if (node.scrollWidth > node.clientWidth + 2 && /auto|scroll/.test(getComputedStyle(node).overflowX)) return true;
    return false;
  }
  function lay(x) { drag.panes.forEach(function (pane) { pane.style.transform = x ? 'translateX(' + x.toFixed(1) + 'px)' : ''; }); }
  function finish(go) {
    var done = drag;
    drag = null;
    if (!done.on) return;
    done.panes.forEach(function (pane) {
      pane.classList.remove('tf-swiping');
      var from = pane.style.transform;
      pane.style.transform = '';
      if (!go && from && !reduce.matches) pane.animate([{ transform: from }, { transform: 'none' }], { duration: 200, easing: 'cubic-bezier(.22,.8,.26,1)' });
    });
    if (go) {
      mute = false;
      go.click();
      go.scrollIntoView({ block: 'nearest', inline: 'center', behavior: reduce.matches ? 'auto' : 'smooth' });
    }
  }
  document.addEventListener('touchstart', function (event) {
    if (drag) { finish(null); return; }
    if (event.touches.length !== 1) return;
    var t = event.touches[0], node = event.target;
    // 最左邊、最右邊留給 iPhone 自己的返回手勢。
    // 體檢的滑桿和圖在 shadow root 裡，要看整條路徑。
    if (!node.closest || t.clientX < 26 || t.clientX > innerWidth - 26 || event.composedPath().some(function (item) { return item.nodeType === 1 && item.matches(BUSY); })) return;
    var rule = SWIPES.filter(function (item) { return node.closest(item.area); })[0];
    if (!rule || sideways(node, node.closest(rule.area))) return;
    drag = { rule: rule, x: t.clientX, y: t.clientY, at: event.timeStamp, on: false, dx: 0, panes: [] };
  }, { passive: true });
  document.addEventListener('touchmove', function (event) {
    if (!drag) return;
    var t = event.touches[0], dx = t.clientX - drag.x, dy = t.clientY - drag.y;
    if (!drag.on) {
      if (Math.abs(dx) < 14 && Math.abs(dy) < 14) return;
      // 拇指往上滑時會帶一點斜，要明顯是橫的才算換分頁。
      if (Math.abs(dx) < Math.abs(dy) * 2) { drag = null; return; }
      var seen = function (item) { return item.getClientRects().length > 0; };
      drag.tabs = Array.prototype.filter.call(document.querySelectorAll(drag.rule.tabs), seen);
      drag.panes = Array.prototype.filter.call(document.querySelectorAll(drag.rule.panes), seen);
      drag.now = drag.tabs.findIndex(drag.rule.on);
      if (drag.now < 0) { drag = null; return; }
      drag.on = true; letGo();
      drag.panes.forEach(function (pane) { pane.classList.add('tf-swiping'); });
    }
    drag.dx = dx;
    var next = drag.tabs[drag.now + (dx < 0 ? 1 : -1)];
    // 隔壁沒有分頁時拉得比較重。
    lay(dx * (next ? .55 : .18));
  }, { passive: true });
  document.addEventListener('touchend', function (event) {
    if (!drag) return;
    var fast = Math.abs(drag.dx) / Math.max(1, event.timeStamp - drag.at) > .45, far = Math.abs(drag.dx) > Math.min(110, innerWidth * .28);
    finish(drag.on && (far || (fast && Math.abs(drag.dx) > 34)) ? drag.tabs[drag.now + (drag.dx < 0 ? 1 : -1)] : null);
  }, { passive: true });
  document.addEventListener('touchcancel', function () { if (drag) finish(null); }, { passive: true });

  /* ---------- 滑桿：每過一格震一下 ---------- */
  // iPhone 原生滑桿不會震，也要剛好按到圓鈕才拖得動；蓋一層會震的，按在哪裡都能拖。
  function slider(input) {
    if (!input || input.dataset.tfSlide) return;
    input.dataset.tfSlide = '1';
    var feel = window.StockBotHaptics || {}, box = document.createElement('span'), last = input.value;
    box.style.cssText = 'position:relative;display:block;width:100%';
    box.setAttribute('data-no-swipe', '');
    input.before(box); box.appendChild(input);
    input.addEventListener('input', function () { if (input.value !== last) { last = input.value; if (feel.tick) feel.tick(); } });
    var top = feel.dragSurface && feel.dragSurface(box, true), hold = null;
    if (!top) return;
    function to(x) {
      var r = input.getBoundingClientRect(), min = +input.min, max = +input.max, step = +input.step || 1;
      var value = min + Math.round(Math.max(0, Math.min(1, (x - r.left - 14) / (r.width - 28))) * (max - min) / step) * step;
      if (value === +input.value) return;
      last = input.value; input.value = value;
      input.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
    }
    top.addEventListener('pointerdown', function (event) { if (event.isPrimary) hold = { x: event.clientX, y: event.clientY, on: false }; });
    top.addEventListener('pointermove', function (event) {
      if (!hold) return;
      var dx = Math.abs(event.clientX - hold.x), dy = Math.abs(event.clientY - hold.y);
      if (!hold.on) { if (Math.max(dx, dy) < 5) return; if (dy > dx) { hold = null; return; } hold.on = true; }
      to(event.clientX);
    });
    top.addEventListener('pointerup', function (event) { if (hold) to(event.clientX); hold = null; });
    top.addEventListener('pointercancel', function () { hold = null; });
  }
  window.StockBotSlide = slider;
  var looking = false;
  function sliders() {
    if (looking) return;
    looking = true;
    requestAnimationFrame(function () { looking = false; document.querySelectorAll('[data-sell-slide],.im-history-slider input').forEach(slider); });
  }
  new MutationObserver(sliders).observe(document.documentElement, { childList: true, subtree: true });
  sliders();

  /* ---------- 5. 個股搜尋 ---------- */
  function seenKey() { return 'sb-seen-stocks:' + (document.body.dataset.sbUser || ''); }
  function seen() { try { var list = JSON.parse(localStorage.getItem(seenKey()) || '[]'); return Array.isArray(list) ? list.filter(function (row) { return row && CODE.test(row.c); }) : []; } catch (e) { return []; } }
  function remember() {
    if (location.pathname !== '/web/stock-analysis') return;
    var title = document.querySelector('#sp-detail .wbk-head h3'), code = new URLSearchParams(location.search).get('code') || '';
    var name = title && title.firstChild ? title.firstChild.textContent.trim() : '';
    if (!name || !CODE.test(code)) return;
    try { localStorage.setItem(seenKey(), JSON.stringify([{ c: code, n: name }].concat(seen().filter(function (row) { return row.c !== code; })).slice(0, 8))); } catch (e) { /* 存不了就不記 */ }
  }
  function row(code, html) { return '<a href="' + esc(link('/web/stock-analysis?code=' + encodeURIComponent(code))) + '" data-app-nav="1">' + html + '</a>'; }
  function search() {
    var form = document.querySelector('.sk-search');
    if (!form || form.dataset.tf) return;
    form.dataset.tf = '1';
    var input = form.elements.q, found = document.createElement('div'), past = document.createElement('div'), timer = 0, turn = 0, known = new Map();
    var now = location.pathname === '/web/stock-analysis' ? new URLSearchParams(location.search).get('code') : '';
    var list = seen().filter(function (item) { return item.c !== now; });   // 個股頁的「換一檔」不列正在看的這檔
    found.className = 'sk-found'; found.hidden = true;
    past.className = 'sk-seen'; past.dataset.noSwipe = '';
    past.innerHTML = '<small>最近看過</small>' + list.map(function (item) { return row(item.c, esc(item.n)); }).join('');
    past.hidden = !list.length;
    form.after(found, past);
    function show(rows, word) {
      found.innerHTML = rows.map(function (item) {
        var at = item.n.toLowerCase().indexOf(word.toLowerCase());
        return row(item.c, '<span>' + (at < 0 ? esc(item.n) : esc(item.n.slice(0, at)) + '<mark>' + esc(item.n.slice(at, at + word.length)) + '</mark>' + esc(item.n.slice(at + word.length))) + '</span><small>' + esc(item.c) + '</small>');
      }).join('');
      found.hidden = !rows.length;
      past.hidden = !!rows.length || !list.length;
    }
    input.addEventListener('input', function (event) {
      clearTimeout(timer);
      var word = input.value.trim(), mine = ++turn;
      if (!word) { show([], ''); return; }
      if (event.isComposing) return;        // 注音還沒選字
      if (known.has(word)) { show(known.get(word), word); return; }
      timer = setTimeout(function () {
        fetch(link('/web/api/stock-suggest?q=' + encodeURIComponent(word)), { credentials: 'same-origin' }).then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (data) {
          known.set(word, data.items);
          if (mine === turn && form.isConnected) show(data.items, word);
        }).catch(function () { /* 建議出不來時，照樣可以按「查詢」 */ });
      }, 180);
    });
    input.addEventListener('compositionend', function () { input.dispatchEvent(new Event('input')); });
  }
  function page() { remember(); search(); }
  ['DOMContentLoaded', 'stockbot:pagecontentready', 'stockbot:page-ready'].forEach(function (name) { document.addEventListener(name, page); });
  if (document.readyState !== 'loading') page();
})();
