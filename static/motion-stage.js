/*
 * 各頁的進場，手感和 motion-depth.js 同一套。
 * 1. 點一列或一張卡片進到下一頁：那一塊從原本的位置放大到整個畫面。
 * 2. 往下滑：卡片和清單進到畫面時才浮上來；滑得很快時不動，免得擋住內容。
 * 3. K 線一根一根長出來、個股分數轉上去、小圖畫出來。
 * 4. 產業熱力圖一格一格浮出來，換期間時格子滑到新位置；排行榜前三名依序升上頒獎台、名單由上往下排進來。
 * 每次進頁只播一次；只動畫面不改數字，開了「減少動態效果」就全部不動。
 */
(function () {
  'use strict';
  if (window.StockBotStage) return;
  var OUT = 'cubic-bezier(.22,.8,.26,1)', SPRING = 'cubic-bezier(.2,1.2,.35,1)';
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  function still() { return reduce.matches || document.hidden || !Element.prototype.animate; }
  function page() { return document.getElementById('app-page-content'); }
  function list(nodes) { return Array.prototype.slice.call(nodes); }

  /* ---------- 1. 從點的地方放大 ---------- */
  var from = null;
  document.addEventListener('click', function (event) {
    from = null;
    var link = event.target.closest && event.target.closest('#app-page-content a[href]');
    if (!link || still() || event.metaKey || event.ctrlKey || link.target === '_blank' || link.closest('nav,[role="tablist"],.tabs,.wbx-tabs,.sp-top')) return;
    var url = new URL(link.href, location.href);
    if (url.origin !== location.origin || !/^\/web\//.test(url.pathname) || (url.pathname === location.pathname && !url.searchParams.get('group'))) return;
    var node = link.closest('dialog,.position-card,li,tr') || link, r = node.getBoundingClientRect();
    if (r.width < 110 || r.height < 34 || r.height > innerHeight * .95) return;
    var paint = node, color = 'rgba(0, 0, 0, 0)';
    while (paint && /^(transparent|rgba\(.*, 0\))$/.test(color)) { color = getComputedStyle(paint).backgroundColor; paint = paint.parentElement; }
    from = { top: r.top, left: r.left, right: innerWidth - r.right, bottom: innerHeight - r.bottom, round: getComputedStyle(node).borderTopLeftRadius || '14px', color: color, at: performance.now() };
  }, true);
  function grow() {
    var start = from;
    from = null;
    if (!start || still() || performance.now() - start.at > 6000) return;
    var head = document.querySelector('.app-header'), foot = document.querySelector('.app-bottom-nav');
    var top = Math.max(0, head ? head.getBoundingClientRect().bottom : 0), low = foot && foot.getClientRects().length ? innerHeight - foot.getBoundingClientRect().top : 0;
    var sheet = document.createElement('i');
    sheet.className = 'sb-grow'; sheet.setAttribute('aria-hidden', 'true');
    sheet.style.background = start.color;
    document.body.appendChild(sheet);
    function inset(a, b, c, d, r) { return 'inset(' + [a, b, c, d].map(function (v) { return Math.max(0, v).toFixed(1) + 'px'; }).join(' ') + ' round ' + r + ')'; }
    sheet.animate([
      { clipPath: inset(start.top, start.right, start.bottom, start.left, start.round), opacity: 1 },
      { clipPath: inset(top, 0, low, 0, '20px'), opacity: .9, offset: .55 },
      { clipPath: inset(top, 0, low, 0, '0px'), opacity: 0 }], { duration: 420, easing: OUT, fill: 'forwards' });
    setTimeout(function () { sheet.remove(); }, 420);
  }
  document.addEventListener('stockbot:skeleton', grow);
  document.addEventListener('stockbot:pageleaving', grow);

  /* ---------- 2. 滑到才浮上來 ---------- */
  var speed = 0, lastY = 0, lastAt = 0;
  addEventListener('scroll', function () {
    var now = performance.now();
    if (now - lastAt > 8) { speed = (scrollY - lastY) / (now - lastAt); lastY = scrollY; lastAt = now; }
  }, { passive: true });
  var known = new WeakSet();
  var rising = window.IntersectionObserver ? new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (!entry.isIntersecting) return;
      rising.unobserve(entry.target);
      // 只有正在往下滑、而且不是一下甩到底時才動。
      if (still() || performance.now() - lastAt > 200 || speed <= 0 || speed > 3.2 || entry.boundingClientRect.top < innerHeight * .5) return;
      entry.target.animate([{ opacity: .2, translate: '0 30px', scale: '.965' }, { opacity: 1, translate: '0 0', scale: '1' }], { duration: 420, easing: OUT });
    });
  }) : null;
  // 比畫面高的就往裡面找，找到一張張卡片或一列列為止。
  function units(node, out, depth) {
    list(node.children).forEach(function (child) {
      if (out.length > 160 || /^(SCRIPT|STYLE|DIALOG|TEMPLATE|LINK)$/.test(child.tagName) || !(child instanceof HTMLElement)) return;
      var r = child.getBoundingClientRect();
      if (r.width < 60 || r.height < 24 || r.bottom < innerHeight) return;
      if (/fixed|sticky|absolute/.test(getComputedStyle(child).position)) return;
      if (r.height > innerHeight * .55 && depth < 9 && child.children.length) { units(child, out, depth + 1); return; }
      if (r.top > innerHeight - 40) out.push(child);
    });
    return out;
  }
  function watch() {
    if (!rising || !page() || still()) return;
    units(page(), [], 0).forEach(function (node) { if (!known.has(node)) { known.add(node); rising.observe(node); } });
  }

  /* ---------- 3、4. 各種圖和清單自己的進場 ---------- */
  function rise(nodes, step, frames, ms, ease) {
    nodes.forEach(function (node, i) { node.animate(frames, { duration: ms || 420, delay: i * step, easing: ease || OUT, fill: 'backwards' }); });
  }
  function onScreen(node) { var r = node.getBoundingClientRect(); return r.height > 0 && r.top < innerHeight && r.bottom > 0; }

  // 數字由 from (預設 0) 跑到原本的值，最後一定放回原本的文字。
  // 只改文字節點的內容。整個換掉 (textContent =) 會讓瀏覽器每一格都把整頁樣式重算一次，手機上就會卡。
  function write(node, text) {
    var only = node.childNodes.length === 1 && node.firstChild;
    if (only && only.nodeType === 3) only.data = text; else node.textContent = text;
  }
  var counting = new WeakMap();   // 還在跑的數字：畫面上的字和真正的終點；重跑時才不會把途中的數字當成終點
  function count(node, ms, delay, from) {
    var live = counting.get(node), final = live && live.shown === node.textContent ? live.final : node.textContent;
    var found = final.match(/^([+\-−]?)([\d,]+(?:\.\d+)?)(.*)$/), start = performance.now() + (delay || 0);
    // animFinal 是全站共用的記號：別的程式要讀這個數字時讀它，不會讀到途中的；已經有別支在跑就不搶。
    if (!found || node.children.length || (node.dataset.animFinal && !live)) return;
    var minus = /[\-−]/.test(found[1]), size = parseFloat(found[2].replace(/,/g, '')), to = minus ? -size : size, first = from || 0;
    var digits = (found[2].split('.')[1] || '').length, comma = found[2].indexOf(',') > 0, mine = { final: final, shown: node.textContent };
    counting.set(node, mine);
    node.dataset.animFinal = final;
    function done() { counting.delete(node); delete node.dataset.animFinal; }
    (function step(now) {
      if (counting.get(node) !== mine) return;
      if (!node.isConnected || node.textContent !== mine.shown) { done(); return; }   // 途中有新行情寫進來就讓給它
      var p = Math.max(0, Math.min(1, (now - start) / ms)), value = first + (to - first) * (1 - Math.pow(1 - p, 3)), text = Math.abs(value).toFixed(digits);
      var sign = value < 0 ? (minus ? found[1] : '-') : minus ? '' : found[1];
      mine.shown = p < 1 ? sign + (comma ? Number(text).toLocaleString('en-US', { minimumFractionDigits: digits }) : text) + found[3] : final;
      write(node, mine.shown);
      if (p < 1) requestAnimationFrame(step); else done();
    })(performance.now());
  }

  function score(box) {
    var ring = box.querySelector('.wbk-ring'), text = ring && ring.querySelector('i'), end = ring && parseFloat(ring.style.getPropertyValue('--p')), start = performance.now();
    if (!(end > 0)) return;
    (function step(now) {
      var p = Math.max(0, Math.min(1, (now - start) / 900));
      ring.style.setProperty('--p', p < 1 ? (end * (1 - Math.pow(1 - p, 3))).toFixed(1) : String(end));
      if (p < 1 && ring.isConnected) requestAnimationFrame(step);
    })(start);
    if (text) count(text, 900);
    rise(list(box.querySelectorAll('.wbk-seg > i')), 120, [{ transform: 'scaleX(0)', transformOrigin: '0 50%' }, { transform: 'none', transformOrigin: '0 50%' }]);
  }
  function mini(svg) {
    svg.animate([{ clipPath: 'inset(-4px 100% -4px -4px)' }, { clipPath: 'inset(-4px)' }], { duration: 700, delay: Math.max(0, Math.min(400, svg.getBoundingClientRect().top - 380)), easing: OUT, fill: 'backwards' });
  }
  function tiles(grid) {
    var all = list(grid.children).filter(onScreen), a = grid.getBoundingClientRect();
    all.forEach(function (tile) {
      var r = tile.getBoundingClientRect(), far = Math.hypot(r.left - a.left, r.top - a.top);
      tile.animate([{ opacity: 0, scale: '.6' }, { opacity: 1, scale: '1' }], { duration: 420, delay: far * .7, easing: SPRING, fill: 'backwards' });
      var value = tile.querySelector('strong');
      if (value) count(value, 700, far * .7);
    });
  }
  // 熱力圖換期間或分類：同一個族群從舊的位置和大小滑到新的，沒有的才淡進來。
  var oldMap = null;
  document.addEventListener('stockbot:pageleaving', function () {
    var grid = page() && page().querySelector('.im-map.im-deck-latest');
    oldMap = null;
    if (!grid || still() || !onScreen(grid)) return;
    var a = grid.getBoundingClientRect(), box = {};
    list(grid.children).forEach(function (tile) {
      var r = tile.getBoundingClientRect();
      box[tile.dataset.imKey] = { x: r.left - a.left, y: r.top - a.top, w: r.width, h: r.height, color: getComputedStyle(tile).backgroundColor };
    });
    oldMap = { at: performance.now(), box: box };
  });
  function heatmap(grid) {
    var old = oldMap && performance.now() - oldMap.at < 8000 ? oldMap.box : null, a = grid.getBoundingClientRect(), all = list(grid.children);
    oldMap = null;
    if (!old || !all.some(function (tile) { return old[tile.dataset.imKey]; })) {
      all.filter(onScreen).forEach(function (tile) {
        var r = tile.getBoundingClientRect(), wait = Math.min(420, Math.hypot(r.left - a.left, r.top - a.top) * .7);
        tile.animate([{ opacity: 0, scale: '.84' }, { opacity: 1, scale: '1' }], { duration: 420, delay: wait, easing: OUT, fill: 'backwards' });
        var value = tile.querySelector('strong');
        if (value) count(value, 700, wait);
      });
      return;
    }
    all.forEach(function (tile) {
      var was = old[tile.dataset.imKey], r = tile.getBoundingClientRect();
      if (!was) { tile.animate([{ opacity: 0, scale: '.84' }, { opacity: 1, scale: '1' }], { duration: 280, delay: 200, easing: OUT, fill: 'backwards' }); return; }
      tile.animate([
        { left: was.x + 'px', top: was.y + 'px', width: was.w + 'px', height: was.h + 'px', backgroundColor: was.color },
        { left: r.left - a.left + 'px', top: r.top - a.top + 'px', width: r.width + 'px', height: r.height + 'px', backgroundColor: getComputedStyle(tile).backgroundColor }
      ], { duration: 420, easing: 'cubic-bezier(.45,.05,.3,1)' });
    });
  }
  // 頒獎台：第三、第二、第一依序升起，名次牌最後落下。
  function stand(cards) {
    cards.slice().reverse().forEach(function (card, i) {
      var delay = i * 160, place = card.querySelector('.lb-place'), value = card.querySelector('.lb-performance');
      // 只用 transform 和 opacity：iPhone 的 Safari 遇到 clip-path 每一格都要重畫整張卡。
      card.animate([{ transform: 'translateY(64px)', opacity: 0 }, { transform: 'translateY(0)', opacity: 1 }], { duration: 420, delay: delay, easing: OUT, fill: 'backwards' });
      if (place) place.animate([{ transform: 'translateY(-18px)', opacity: 0 }, { transform: 'translateY(0)', opacity: 1 }], { duration: 280, delay: delay + 280, easing: SPRING, fill: 'backwards' });
      if (value) count(value, 700, delay + 120);
    });
  }
  function podium(board) {
    if (board.classList.contains('has-podium')) {
      stand(list(board.querySelectorAll('[data-podium]')));
      rise(list(board.querySelectorAll('.lb-member:not([data-podium])')).filter(onScreen).slice(0, 8), 60, [{ opacity: 0, translate: '0 24px' }, { opacity: 1, translate: '0 0' }], 420);
      return;
    }
    var rows = list(board.querySelectorAll('.lb-member')).filter(onScreen).slice(0, 8), top = rows.slice(0, 3).reverse();
    top.forEach(function (row, i) {
      var delay = i * 160, place = row.querySelector('.lb-place'), value = row.querySelector('.lb-performance');
      row.animate([{ opacity: 0, translate: '0 46px', scale: '.94' }, { opacity: 1, translate: '0 0', scale: '1' }], { duration: 420, delay: delay, easing: SPRING, fill: 'backwards' });
      if (place) place.animate([{ scale: '0', rotate: '-120deg' }, { scale: '1', rotate: '0deg' }], { duration: 420, delay: delay + 160, easing: SPRING, fill: 'backwards' });
      if (value) count(value, 700, delay);
    });
    rise(rows.slice(3), 60, [{ opacity: 0, translate: '0 24px' }, { opacity: 1, translate: '0 0' }]);
  }
  function rows(selector) {
    return function (box) { rise(list(box.querySelectorAll(selector)).filter(onScreen).slice(0, 12), 45, [{ opacity: 0, translate: '34px 0' }, { opacity: 1, translate: '0 0' }]); };
  }
  function ranking(box) {
    rows('li,a.im-rank-row')(box);
    rise(list(box.querySelectorAll('.im-rank-bar > s')).filter(onScreen).slice(0, 12), 45, [{ transform: 'scaleX(0)' }, { transform: 'scaleX(1)' }]);
  }
  // 輪動圖：每顆泡泡從前一天的位置走到現在，到了才寫名字。
  function travel(svg) {
    list(svg.querySelectorAll('.im-rotation-group')).forEach(function (group, i) {
      var way = (group.dataset.imWay || '').split(' ').map(function (p) { return p.split(',').map(Number); });
      var dot = group.querySelector('.im-current-dot'), tail = group.querySelector('.im-tail'), name = group.querySelector('.im-bubble-name');
      var end = way[way.length - 1], wait = i * 45, time = way.length > 1 ? 700 : 280;
      if (!dot) return;
      dot.animate(way.map(function (p, k) {
        return { transform: 'translate(' + (p[0] - end[0]) + 'px,' + (p[1] - end[1]) + 'px)', opacity: k || way.length < 2 ? 1 : .2 };
      }).concat(way.length < 2 ? [{ transform: 'none', opacity: 1 }] : []), { duration: time, delay: wait, easing: 'cubic-bezier(.45,.05,.3,1)', fill: 'backwards' });
      if (tail && tail.getTotalLength) {
        var length = tail.getTotalLength();
        tail.animate([{ strokeDasharray: length + ' ' + length, strokeDashoffset: length }, { strokeDasharray: length + ' ' + length, strokeDashoffset: 0 }], { duration: time, delay: wait, easing: 'cubic-bezier(.45,.05,.3,1)', fill: 'backwards' });
      }
      if (name) name.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 280, delay: wait + time - 120, easing: OUT, fill: 'backwards' });
    });
  }
  // 產業總覽：變強變弱的長條往中間推，三個代表從昨天的位置滑到今天。
  function shift(box) {
    rise(list(box.querySelectorAll('.im-breadth s')), 0, [{ transform: 'scaleX(0)' }, { transform: 'scaleX(1)' }], 420);
    list(box.querySelectorAll('.im-breadth > b')).forEach(function (b) { b.animate([{ opacity: 0, translate: '0 10px' }, { opacity: 1, translate: '0 0' }], { duration: 420, easing: OUT, fill: 'backwards' }); });
    list(box.querySelectorAll('.im-shift')).forEach(function (track, i) {
      var from = track.querySelector('u'), to = track.querySelector('em'), bar = track.querySelector('s'), wait = 280 + i * 120;
      var gap = from.getBoundingClientRect().left + from.offsetWidth / 2 - to.getBoundingClientRect().left - to.offsetWidth / 2;
      to.animate([{ transform: 'translateX(' + gap + 'px)' }, { transform: 'none' }], { duration: 420, delay: wait, easing: 'cubic-bezier(.45,.05,.3,1)', fill: 'backwards' });
      bar.animate([{ transform: 'scaleX(0)', transformOrigin: gap < 0 ? '0 50%' : '100% 50%' }, { transform: 'scaleX(1)', transformOrigin: gap < 0 ? '0 50%' : '100% 50%' }], { duration: 420, delay: wait, easing: 'cubic-bezier(.45,.05,.3,1)', fill: 'backwards' });
    });
  }
  function wipe(svg) { svg.animate([{ clipPath: 'inset(-8px 100% -8px -8px)' }, { clipPath: 'inset(-8px)' }], { duration: 1200, easing: 'cubic-bezier(.45,.05,.3,1)' }); }
  function bars(box) {
    rise(list(box.querySelectorAll('.hv2-row:not([hidden]) .hv2-cbar > i')).slice(0, 8), 60, [{ transform: 'scaleX(0)', transformOrigin: 'left center' }, { transform: 'scaleX(1)', transformOrigin: 'left center' }]);
  }

  // [選擇器, 怎麼進場, 進頁後多久內出現才算進場 (之後才出現的是使用者自己切換的), 點過畫面是否也算]
  var ACTS = [
    ['#sp-detail .sp-score', score, 15000], ['#sp-detail .sp-mini', mini, 15000],
    ['.im-rotation-plot', travel, 8000], ['.im-daily-rotation', shift, 8000],
    ['.im-map.im-deck-latest', heatmap, 8000], ['.im-grid:not(.im-map)', tiles, 2500], ['.lb-standings', podium, 2500], ['.lb-long-chart,.rank-chart-panel > svg', wipe, 600000],
    ['.etf-radar-results', rows('[data-etf-row]'), 2500], ['.im-rank-list,.im-section ol', ranking, 2500],
    ['[data-home-contribution-rows]', bars, 600000]
  ];
  var acted = new WeakSet(), came = performance.now(), tapped = 0;
  document.addEventListener('click', function () { tapped = performance.now(); }, true);
  var stage = window.IntersectionObserver ? new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (!entry.isIntersecting) return;
      stage.unobserve(entry.target);
      if (still()) return;
      var act = ACTS.filter(function (item) { return entry.target.matches(item[0]); })[0];
      if (act && inTime(act)) act[1](entry.target);
    });
  }) : null;
  function inTime(act) { return performance.now() - (act[3] ? Math.max(came, tapped) : came) < act[2]; }
  function scan() {
    if (!stage || !page()) return;
    ACTS.forEach(function (act) {
      list(page().querySelectorAll(act[0])).forEach(function (node) { 
        if (acted.has(node)) return;
        acted.add(node);
        // 點了才出現、已經在畫面上的，畫出來之前就開始，免得先閃一下完整的樣子。
        if (act[3] && !still() && onScreen(node) && inTime(act)) { stage.unobserve(node); act[1](node); } else stage.observe(node);
      });
    });
  }
  var queued = 0;
  function soon() { if (!queued) queued = requestAnimationFrame(function () { queued = 0; scan(); }); }

  // K 線：由左到右一根一根長出來，均線跟著畫。
  function candles(svg) {
    if (!svg || still() || !svg.viewBox) return;
    var width = svg.viewBox.baseVal.width || 1;
    list(svg.children).forEach(function (node) {
      var name = node.getAttribute('class') || '';
      if (/wbk-line/.test(name)) {
        node.animate([{ clipPath: 'inset(-6px 100% -6px -6px)' }, { clipPath: 'inset(-6px)' }], { duration: 900, delay: 120, easing: 'linear', fill: 'backwards' });
      } else if (/wbk-(s|f)-(up|down)/.test(name) && /^(line|rect)$/.test(node.tagName)) {
        var x = parseFloat(node.getAttribute('x') || node.getAttribute('x1')) || 0;
        node.style.transformBox = 'fill-box'; node.style.transformOrigin = /wbk-pale/.test(name) ? '50% 100%' : '50% 50%';
        node.animate([{ transform: 'scaleY(0)', opacity: 0 }, { transform: 'scaleY(1)', opacity: 1 }], { duration: 280, delay: x / width * 760, easing: SPRING, fill: 'backwards' });
      }
    });
  }

  function arrive() {
    came = performance.now();
    lastY = scrollY; speed = 0;
    scan();
    setTimeout(watch, 500); setTimeout(watch, 2500);
  }
  document.addEventListener('stockbot:pagecontentready', arrive);
  function start() {
    new MutationObserver(soon).observe(page() || document.body, { childList: true, subtree: true });
    arrive();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true }); else start();

  // 其他檔案把自己的進場加進來；again 讓一塊內容下次出現時重播。
  function add(selector, play, ms, onTap) { ACTS.push([selector, play, ms, onTap]); soon(); }
  function again(root) {
    ACTS.forEach(function (act) { if (act[3]) list(root.querySelectorAll(act[0])).forEach(function (node) { acted.delete(node); }); });
    soon();
  }
  window.StockBotStage = { candles: candles, count: count, onScreen: onScreen, add: add, again: again };
})();
