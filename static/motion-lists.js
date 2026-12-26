/*
 * 選股、持股分頁、通知台、勳章的進場，以及排序和篩選時的移動。
 * 1. 過去成績的長條從零長出來；換檔數時同一根長條從舊高度變到新高度，換年份時數字接著跑。
 * 2. 規則的步驟：圓圈一顆一顆出現，中間的線往下接。
 * 3. 選股卡片依序上來，小走勢畫出來，法人天數一格一格亮。
 * 4. 交易紀錄、通知台、勳章進度、體檢的方塊各自進場。
 * 5. 排序或篩選後，留著的那幾列從舊位置滑到新位置。
 * 時機由 motion-stage.js 判斷：進頁或自己點開才播，背景更新不播。
 */
(function () {
  'use strict';
  if (window.StockBotLists || !window.StockBotStage) return;
  window.StockBotLists = true;
  var stage = window.StockBotStage;
  var OUT = 'cubic-bezier(.22,.8,.26,1)', MOVE = 'cubic-bezier(.45,.05,.3,1)', SPRING = 'cubic-bezier(.2,1.2,.35,1)';
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  function still() { return reduce.matches || document.hidden || !Element.prototype.animate; }
  function list(nodes) { return Array.prototype.slice.call(nodes); }
  function visible(node) { return node.getClientRects().length > 0; }
  function play(node, frames, ms, delay, ease, extra) {
    return node.animate(frames, Object.assign({ duration: ms, delay: delay || 0, easing: ease || OUT, fill: 'backwards' }, extra));
  }

  // 同一份內容被背景重畫時不要再播；換頁或自己切分頁才重新算。
  var played = new Set();
  function first(name) { if (played.has(name)) return false; played.add(name); return true; }
  document.addEventListener('stockbot:pagecontentready', function () { played.clear(); });
  document.addEventListener('click', function (event) {
    if (!event.target.closest) return;
    if (event.target.closest('#wb-tabs,[data-wbx],.sw-sizes')) played.clear();
    var tab = event.target.closest('[data-p2-view]');
    if (tab) requestAnimationFrame(function () { var panel = document.getElementById('p2-panel-' + tab.dataset.p2View); if (panel) stage.again(panel); });
  }, true);

  /* ---------- 1. 過去成績 ---------- */
  var BAR = { pseudoElement: '::after' };
  function rate(text) { return parseFloat(text.replace('−', '-')); }
  // 百分比從舊值跑到新值。
  function roll(node, was) { var from = rate(was); if (!isNaN(from)) stage.count(node, 420, 0, from); }
  var lastYears = null;
  function years(box) {
    if (lastYears && performance.now() - lastYears.at < 1000) { lastYears.box = box; return; }
    if (!first('years:' + box.textContent)) return;
    list(box.children).forEach(function (year, i) {
      list(year.querySelectorAll('.sw-bars i')).forEach(function (bar, k) { play(bar, [{ transform: 'scaleY(0)' }, { transform: 'scaleY(1)' }], 420, i * 60 + k * 60, SPRING, BAR); });
      list(year.querySelectorAll('b,small')).slice(0, 2).forEach(function (text) { stage.count(text, 700, i * 60); });
    });
  }
  // 買 3 檔換成買 5 檔：讀出原本那一組的高度，新的一組從那裡變過去。
  document.addEventListener('change', function (event) {
    if (still() || !event.target.matches || !event.target.matches('[name="sw-size"]')) return;
    var root = event.target.closest('.sw-mode') || document, old = lastYears && lastYears.box;
    var now = list(root.querySelectorAll('.sw-years')).filter(visible)[0];
    if (!old || !old.isConnected) old = list(root.querySelectorAll('.sw-years')).filter(function (box) { return box !== now; })[0];
    if (!now || !old || old === now) return;
    lastYears = { at: performance.now(), box: now };
    var before = list(old.querySelectorAll('.sw-bars i')), words = list(old.querySelectorAll('b,small'));
    list(now.querySelectorAll('.sw-bars i')).forEach(function (bar, i) {
      if (!before[i]) return;
      var a = before[i].style, b = bar.style;
      play(bar, [{ top: a.getPropertyValue('--t'), height: a.getPropertyValue('--h') }, { top: b.getPropertyValue('--t'), height: b.getPropertyValue('--h') }], 420, 0, MOVE, BAR);
    });
    list(now.querySelectorAll('b,small')).forEach(function (text, i) { if (words[i] && /%$/.test(text.textContent)) roll(text, words[i].textContent); });
  });
  function decade(box) {
    if (!first('decade')) return;
    list(box.children).forEach(function (year, i) {
      list(year.querySelectorAll('i')).forEach(function (bar) {
        var origin = '50% ' + (bar.style.getPropertyValue('--o') || '100%');
        play(bar, [{ transform: 'scaleY(0)', transformOrigin: origin }, { transform: 'scaleY(1)', transformOrigin: origin }], 420, i * 45, SPRING);
      });
    });
  }
  document.addEventListener('click', function (event) {
    var year = event.target.closest && event.target.closest('[data-gm-year]'), card = year && year.closest('.sw-card');
    if (!card || still()) return;
    var spots = list(card.querySelectorAll('[data-gm-mine],[data-gm-market]')), was = spots.map(function (spot) { return spot.textContent; });
    requestAnimationFrame(function () {
      spots.forEach(function (spot, i) { roll(spot, was[i]); });
      list(year.querySelectorAll('i')).forEach(function (bar) {
        var origin = '50% ' + (bar.style.getPropertyValue('--o') || '100%');
        play(bar, [{ transform: 'scaleY(.82)', transformOrigin: origin }, { transform: 'scaleY(1)', transformOrigin: origin }], 280, 0, SPRING);
      });
    });
  }, true);

  /* ---------- 2. 規則的步驟 ---------- */
  var free = 0;   // 同時進到畫面的幾步排隊出現
  function step(node) {
    var title = node.querySelector('b'), mark = node.querySelector('i'), text = node.lastElementChild;
    if (!title || !mark || !first('step:' + title.textContent)) return;
    var now = performance.now(), wait = Math.max(0, Math.min(700, free - now));
    free = now + wait + 120;
    play(mark, [{ transform: 'scale(0)' }, { transform: 'scale(1)' }], 420, wait, SPRING);
    play(node, [{ transform: 'scaleY(0)', transformOrigin: '50% 0' }, { transform: 'scaleY(1)', transformOrigin: '50% 0' }], 420, wait + 200, MOVE, { pseudoElement: '::before' });
    if (text !== mark) play(text, [{ opacity: 0, translate: '14px 0' }, { opacity: 1, translate: '0 0' }], 280, wait + 60);
  }

  /* ---------- 3. 選股卡片 ---------- */
  function cards(box) {
    var items = list(box.querySelectorAll('.wbx-item')).filter(stage.onScreen).slice(0, 8);
    if (!items.length || !first('cards:' + items.map(function (item) { return (item.querySelector('.wbx-nm') || item).textContent; }).sort().join())) return;
    items.forEach(function (item, i) {
      var wait = i * 60, line = item.querySelector('.wbx-spk svg');
      play(item, [{ opacity: 0, translate: '0 26px' }, { opacity: 1, translate: '0 0' }], 420, wait);
      if (line) play(line, [{ clipPath: 'inset(-4px 100% -4px -4px)' }, { clipPath: 'inset(-4px)' }], 700, wait + 200, MOVE);
      list(item.querySelectorAll('.wbx-dots2 s')).forEach(function (dot, k) { play(dot, [{ transform: 'scale(0)' }, { transform: 'scale(1)' }], 280, wait + 200 + k * 25, SPRING); });
      list(item.querySelectorAll('.wbx-tags > span')).forEach(function (tag, k) { play(tag, [{ opacity: 0, translate: '-8px 0' }, { opacity: 1, translate: '0 0' }], 280, wait + 280 + k * 60); });
    });
  }
  function rise(selector) {
    return function (box) {
      list(box.querySelectorAll(selector)).filter(stage.onScreen).slice(0, 10).forEach(function (node, i) { play(node, [{ opacity: 0, translate: '0 22px' }, { opacity: 1, translate: '0 0' }], 420, i * 45); });
    };
  }

  /* ---------- 4. 交易紀錄、通知台、勳章、體檢 ---------- */
  function trades(box) {
    list(box.querySelectorAll('.p2-event')).filter(stage.onScreen).slice(0, 10).forEach(function (row, i) {
      var wait = i * 45, parts = [['.p2-event-date', '-14px 0'], ['.p2-event-main', '0 12px'], ['.p2-event-value', '14px 0']];
      parts.forEach(function (part) { var node = row.querySelector(part[0]); if (node) play(node, [{ opacity: 0, translate: part[1] }, { opacity: 1, translate: '0 0' }], 420, wait); });
      var value = row.querySelector('.p2-event-value');
      if (value) stage.count(value, 700, wait);
    });
  }
  function rail(box) {
    var dot = box.querySelector('i');
    if (dot) play(dot, [{ left: '0%', opacity: 0 }, { opacity: 1 }], 420, 120, MOVE);
  }
  function part(bar) {
    var end = getComputedStyle(bar).transform;
    play(bar, [{ transform: 'scaleX(0)' }, { transform: end }], 700, Math.max(0, Math.min(280, bar.getBoundingClientRect().left * .7)));
  }
  // 體檢畫在自己的 shadow root，資料也比分頁晚到。
  var waiting = new WeakSet();
  function risk(host, tries) {
    if (tries === undefined) { if (waiting.has(host)) return; waiting.add(host); }
    var root = host.shadowRoot, blocks = root ? list(root.querySelectorAll('#tree > g')) : [], loss = root && root.getElementById('loss');
    if (!blocks.length) { if (host.isConnected && !(tries > 400)) requestAnimationFrame(function () { risk(host, (tries || 0) + 1); }); else waiting.delete(host); return; }
    waiting.delete(host);
    if (loss) stage.count(loss, 700);
    // 方塊圖在下面，滑到才疊起來。
    var eye = new IntersectionObserver(function (entries) {
      if (!entries.some(function (entry) { return entry.isIntersecting; })) return;
      eye.disconnect();
      if (!still()) list(root.querySelectorAll('#tree > g')).forEach(tile);
    }, { threshold: .3 });
    eye.observe(root.getElementById('tree'));
  }
  function tile(block, i) {
    play(block, [{ transform: 'scale(.86)', opacity: 0, transformBox: 'fill-box', transformOrigin: '50% 50%' }, { transform: 'scale(1)', opacity: 1, transformBox: 'fill-box', transformOrigin: '50% 50%' }], 420, i * 60);
  }

  /* ---------- 5. 排序和篩選 ---------- */
  function under(node) {
    var color = '';
    while (node && (!color || /^(transparent|rgba\(.*, 0\))$/.test(color))) { color = getComputedStyle(node).backgroundColor; node = node.parentElement; }
    return color;
  }
  var MOVES = [
    ['#wb-mobile-sort button,.wb-head button', '#wb-rows .wbx-item', '.wbx-nm'],
    ['[data-p2-filter]', '#p2-panel-activity .p2-event', null],
    ['.p3-sort button,.p3-sort a', '#portfolio-v2 .p2-current-list .rows > .position-card', null]
  ];
  document.addEventListener('click', function (event) {
    var rule = !still() && event.target.closest && MOVES.filter(function (item) { return event.target.closest(item[0]); })[0];
    if (!rule) return;
    function name(node) { return rule[2] ? (node.querySelector(rule[2]) || node).textContent : node; }
    function look() { return list(document.querySelectorAll(rule[1])).filter(visible); }
    var was = new Map(), order = look(), until = performance.now() + 1500;
    order.forEach(function (node) { was.set(name(node), node.getBoundingClientRect().top + scrollY); });
    order = order.map(name);
    (function wait() {
      var now = look();
      if (now.length === order.length && now.every(function (node, i) { return name(node) === order[i]; })) { if (performance.now() < until) requestAnimationFrame(wait); return; }
      now.filter(stage.onScreen).forEach(function (node, i) {
        var old = was.get(name(node)), gap = old === undefined ? 0 : old - node.getBoundingClientRect().top - scrollY;
        gap = Math.max(-innerHeight, Math.min(innerHeight, gap));
        if (old === undefined) play(node, [{ opacity: 0, translate: '0 14px' }, { opacity: 1, translate: '0 0' }], 280, 120 + i * 25);
        else if (gap) {
          // 移動時墊上底色，兩列交錯時字才不會疊在一起；往上走的在上面。
          var paint = { position: 'relative', zIndex: gap > 0 ? 2 : 1 }, back = document.createElement('span');
          back.setAttribute('aria-hidden', 'true');
          back.style.cssText = 'position:absolute;inset:-1px 0;z-index:-1;margin:0;pointer-events:none;background:' + under(node);
          node.appendChild(back);
          play(node, [Object.assign({ translate: '0 ' + gap + 'px' }, paint), Object.assign({ translate: '0 0' }, paint)], 420, 0, MOVE).onfinish = function () { back.remove(); };
        }
      });
    })();
  }, true);

  stage.add('.sw-years', years, 600000, true);
  stage.add('.gm-yr', decade, 600000, true);
  stage.add('.sw-step,.wbx-step', step, 600000, true);
  stage.add('.wbx-list', cards, 8000, true);
  stage.add('.wb-review-grid', rise('.wb-review-card,.wb-review-recent li'), 8000, true);
  stage.add('.p2-timeline:has(.p2-event)', trades, 8000, true);
  stage.add('[data-notice-panel]', rise('details.nz,h2,h3,.notice-list > *'), 8000, true);
  stage.add('.nz-rail', rail, 600000, true);
  stage.add('.md-cell .md-bar u', part, 600000, true);
  stage.add('[data-risk-check]', risk, 8000, true);
})();
