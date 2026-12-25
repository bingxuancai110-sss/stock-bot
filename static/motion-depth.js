/*
 * 看得見的動感。
 * 1. 走勢線：畫線時有一顆光點帶著線往前跑；手指按在線上左右滑，看那一天的數字。
 * 2. 面板打開：後面的整個畫面往後退一層，關掉再回來。
 * 3. 按下去：按鈕、卡片、清單會往下沉，放開彈回來。
 * 4. 底部選單：選到的圖示跳一下，線條重新畫一次。
 * 5. 進頁：第一個畫面裡的區塊由上往下接著浮上來。
 * 只動畫面，不改任何數字；都不擋點擊，開了「減少動態效果」就全部不動。
 */
(function () {
  'use strict';
  if (window.StockBotDepth) return;
  var OUT = 'cubic-bezier(.22,.8,.26,1)', SPRING = 'cubic-bezier(.2,1.2,.35,1)';
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  function still() { return reduce.matches || document.hidden || !Element.prototype.animate; }

  /* ---------- 1. 走勢線 ---------- */
  // 找出這條線在某個 x 的高度。
  function heightAt(points, x) {
    for (var i = 1; i < points.length; i++) {
      if (points[i][0] < x) continue;
      var a = points[i - 1], b = points[i], span = b[0] - a[0];
      return span > 0 ? a[1] + (b[1] - a[1]) * (x - a[0]) / span : b[1];
    }
    return points[points.length - 1][1];
  }

  // svg 的座標換成外框裡的位置；兩種圖一種會等比縮放、一種會拉寬，都用實際大小算。
  function place(svg, box, x, y) {
    var view = svg.viewBox.baseVal, s = svg.getBoundingClientRect(), b = box.getBoundingClientRect();
    return [s.left - b.left + x / view.width * s.width, s.top - b.top + y / view.height * s.height];
  }

  function comet(svg, box, points, ms, done, color) {
    if (still() || !svg || points.length < 2 || !svg.getClientRects().length) { if (done) done(); return; }
    var head = document.createElement('i'), start = performance.now(), width = svg.viewBox.baseVal.width;
    head.className = 'sb-comet'; head.setAttribute('aria-hidden', 'true');
    if (color) { head.style.setProperty('--sb-comet-dot', color); head.style.setProperty('--sb-comet', color); }
    if (getComputedStyle(box).position === 'static') box.style.position = 'relative';
    box.appendChild(head);
    var first = points[0][0], last = points[points.length - 1][0];
    function end() { svg.style.clipPath = ''; if (done) done(); }
    (function step(now) {
      if (!svg.isConnected || !head.isConnected) { head.remove(); end(); return; }
      var p = Math.max(0, Math.min(1, (now - start) / ms)), k = p < .5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
      var x = first + (last - first) * k, at = place(svg, box, x, heightAt(points, x));
      svg.style.clipPath = 'inset(-12px ' + (100 - x / width * 100).toFixed(2) + '% -12px -12px)';
      head.style.transform = 'translate(' + at[0].toFixed(1) + 'px,' + at[1].toFixed(1) + 'px)';
      if (p < 1) { requestAnimationFrame(step); return; }
      end();
      // 到終點：散開一圈再消失。
      head.classList.add('is-there');
      setTimeout(function () { head.remove(); }, 420);
    })(start);
  }

  // read(i) 回傳 [日期, [[名稱, 數字文字, 類別], …]]；points 是第一條線的點。
  function scrub(svg, box, points, read) {
    if (!svg || svg.dataset.scrub || !window.PointerEvent) return;
    svg.dataset.scrub = '1'; svg.style.touchAction = 'pan-y';
    var given = points;
    var line = null, tip = null, on = false, seen = -1;
    function show(event) {
      // 圖會跟著行情重畫的，每次都拿最新的點。
      if (typeof given === 'function') points = given();
      if (!points || points.length < 2) return;
      var r = svg.getBoundingClientRect(), x = (event.clientX - r.left) / r.width * svg.viewBox.baseVal.width, near = 0;
      points.forEach(function (point, i) { if (Math.abs(point[0] - x) < Math.abs(points[near][0] - x)) near = i; });
      if (!line) {
        line = document.createElement('i'); tip = document.createElement('div');
        line.className = 'sb-scrub-line'; tip.className = 'sb-scrub-tip';
        line.setAttribute('aria-hidden', 'true'); tip.setAttribute('aria-hidden', 'true');
        if (getComputedStyle(box).position === 'static') box.style.position = 'relative';
        box.append(line, tip);
        if (!still()) tip.animate([{ opacity: 0, scale: '.9' }, { opacity: 1, scale: '1' }], { duration: 120, easing: OUT });
      }
      if (near === seen) return;
      seen = near;
      var at = place(svg, box, points[near][0], points[near][1]), top = place(svg, box, 0, 0)[1], data = read(near);
      line.style.cssText = 'left:' + at[0] + 'px;top:' + top + 'px;height:' + r.height + 'px;--at:' + (at[1] - top) + 'px';
      tip.replaceChildren();
      var day = document.createElement('small'); day.textContent = data[0]; tip.append(day);
      // 各風格的卡片會把小字改成白色，這裡是白底，要壓過去。
      day.style.setProperty('color', '#5b6f82', 'important'); day.style.setProperty('-webkit-text-fill-color', '#5b6f82', 'important');
      data[1].forEach(function (item) { var row = document.createElement('span'), value = document.createElement('b'); row.textContent = item[0] + ' '; value.textContent = item[1].replace(/^[+-]0\.0%$/, '0.0%'); row.append(value); tip.append(row); });
      var half = tip.offsetWidth / 2, wide = box.clientWidth;
      tip.style.left = Math.max(half, Math.min(wide - half, at[0])) + 'px'; tip.style.top = top + 'px';
    }
    function hide() {
      if (!on) return;
      on = false; seen = -1;
      [line, tip].forEach(function (node) {
        if (!node) return;
        if (still()) { node.remove(); return; }
        node.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 120, fill: 'forwards' });
        setTimeout(function () { node.remove(); }, 120);
      });
      line = tip = null;
    }
    svg.addEventListener('pointerdown', function (event) { on = true; show(event); try { svg.setPointerCapture(event.pointerId); } catch (ignore) { /* 沒抓住也能滑 */ } });
    svg.addEventListener('pointermove', function (event) { if (on) show(event); });
    ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(function (name) { svg.addEventListener(name, hide); });
  }

  // 換期間：舊的線直接長成新的線。兩條點數不同，都先取成一樣多點。
  function even(points, width) {
    var out = [];
    for (var i = 0; i <= 72; i++) out.push([width * i / 72, heightAt(points, width * i / 72)]);
    return out;
  }
  function morph(pairs, width, ms, paint, done) {
    var from = pairs.map(function (pair) { return even(pair[0], width); }), to = pairs.map(function (pair) { return even(pair[1], width); }), start = performance.now();
    (function step(now) {
      var p = Math.max(0, Math.min(1, (now - start) / ms)), k = 1 - Math.pow(1 - p, 3);
      if (p >= 1) { done(); return; }
      if (paint(to.map(function (line, n) { return line.map(function (point, i) { return [point[0], from[n][i][1] + (point[1] - from[n][i][1]) * k]; }); })) !== false) requestAnimationFrame(step);
    })(start);
  }

  /* ---------- 2. 面板打開，後面退一層 ---------- */
  var back = [], sunk = null;
  function behind() {
    return ['.app-header', '#app-page-content', '.app-bottom-nav'].map(function (selector) { return document.querySelector(selector); })
      .filter(function (node) { return node && node.getClientRects().length; });
  }
  function sink(box) {
    if (sunk || still() || innerWidth >= 700) return;
    var r = box.getBoundingClientRect();
    // 蓋滿整個畫面的（勳章、回顧）看不到後面，不用退。
    if (r.width >= innerWidth - 2 && r.height >= innerHeight - 2) return;
    sunk = box;
    // 四周補上深色和圓角，後面那一頁才像一張往後退的卡片。
    var frame = document.createElement('i');
    frame.className = 'sb-behind'; frame.setAttribute('aria-hidden', 'true');
    document.body.appendChild(frame);
    back = behind().concat(frame).map(function (node) {
      var at = node.getBoundingClientRect(), origin = (innerWidth / 2 - at.left) + 'px ' + (innerHeight / 2 - at.top) + 'px';
      return node.animate([{ scale: '1', transformOrigin: origin }, { scale: '.93', transformOrigin: origin }], { duration: 280, easing: OUT, fill: 'forwards' });
    });
  }
  function rise() {
    var moves = back;
    back = []; sunk = null;
    moves.forEach(function (move) {
      move.reverse();
      setTimeout(function () { move.cancel(); if (move.effect.target.className === 'sb-behind') move.effect.target.remove(); }, 290);
    });
  }
  // 拖著面板往下：拉多少，後面那一頁就回來多少；放開沒關掉就再退回去。
  document.addEventListener('stockbot:sheetdrag', function (event) {
    if (event.detail.box !== sunk) return;
    back.forEach(function (move) {
      if (event.detail.share) { move.pause(); move.currentTime = 280 * (1 - event.detail.share) * (1 - event.detail.share); }
      else if (move.playState === 'paused') move.play();
    });
  });
  // 換頁時直接歸位：新頁的股名要飛到正確的位置。
  function drop() {
    back.forEach(function (move) { var node = move.effect.target; move.cancel(); if (node.className === 'sb-behind') node.remove(); });
    back = []; sunk = null;
  }
  new MutationObserver(function (records) {
    records.forEach(function (record) {
      var box = record.target;
      if (box.tagName !== 'DIALOG') return;
      if (sunk === box && (!box.open || box.dataset.closing)) rise();
      else if (!sunk && box.open && !box.dataset.closing && box.matches(':modal')) sink(box);
    });
    if (sunk && !sunk.isConnected) rise();
  }).observe(document.documentElement, { subtree: true, attributes: true, attributeFilter: ['open', 'data-closing'] });
  ['stockbot:skeleton', 'stockbot:pageleaving'].forEach(function (name) { document.addEventListener(name, function () { if (sunk) drop(); }); });

  /* ---------- 3. 按下去會沉 ---------- */
  var held = null;
  document.addEventListener('pointerdown', function (event) {
    if (still() || !event.isPrimary || !event.target.closest) return;
    var node = event.target.closest('a,button,summary,[role="button"],label');
    if (!node || node.closest('.app-bottom-nav') || !node.closest('#app-page-content,.app-header,dialog') || node.matches(':disabled,[aria-disabled="true"]')) return;
    var r = node.getBoundingClientRect();
    if (!r.width || r.height > innerHeight * .5) return;
    held = { node: node, x: event.clientX, y: event.clientY, to: r.width > 220 ? '.97' : r.width > 90 ? '.94' : '.88', at: performance.now(), move: null };
    var mine = held;
    // 可能是要捲動：等一下還沒移動才沉下去。
    setTimeout(function () { if (held === mine) press(mine); }, 50);
  }, { passive: true, capture: true });
  function press(hold) { hold.move = hold.node.animate([{ scale: '1' }, { scale: hold.to }], { duration: 120, easing: OUT, fill: 'forwards' }); }
  function release(pressed) {
    var hold = held;
    held = null;
    if (!hold) return;
    if (hold.move) hold.move.cancel();
    if (!hold.node.isConnected || (!pressed && !hold.move)) return;
    hold.node.animate([{ scale: hold.to }, { scale: '1' }], { duration: 280, easing: SPRING });
  }
  document.addEventListener('pointermove', function (event) { if (held && Math.hypot(event.clientX - held.x, event.clientY - held.y) > 10) release(false); }, { passive: true, capture: true });
  document.addEventListener('pointerup', function () { release(true); }, { passive: true, capture: true });
  document.addEventListener('pointercancel', function () { release(false); }, { passive: true, capture: true });

  /* ---------- 4. 底部選單 ---------- */
  document.addEventListener('click', function (event) {
    var link = event.target.closest && event.target.closest('.app-bottom-nav .bottom-inner > a'), icon = link && link.querySelector('svg');
    if (!icon || still()) return;
    icon.animate([{ translate: '0 0', scale: '.86' }, { translate: '0 -5px', scale: '1.14', offset: .45 }, { translate: '0 0', scale: '1' }], { duration: 420, easing: OUT });
    icon.querySelectorAll('path,rect,circle,line,polyline').forEach(function (stroke) {
      var length = stroke.getTotalLength ? stroke.getTotalLength() : 0;
      if (length) stroke.animate([{ strokeDasharray: '0 ' + length }, { strokeDasharray: length + ' ' + length }], { duration: 420, easing: OUT });
    });
  }, true);

  /* ---------- 5. 進頁 ---------- */
  function blocks(root) {
    var node = root, list;
    for (var depth = 0; depth < 5; depth++) {
      list = Array.prototype.filter.call(node.children, function (child) {
        if (/^(SCRIPT|STYLE|DIALOG|TEMPLATE|LINK)$/.test(child.tagName)) return false;
        var r = child.getBoundingClientRect(), style = getComputedStyle(child);
        return r.height > 8 && r.width > 40 && !/fixed|sticky/.test(style.position);
      });
      var tall = list.filter(function (child) { return child.getBoundingClientRect().height > innerHeight * .8; })[0];
      if (list.length > 2 || (!tall && list.length !== 1)) break;
      node = tall || list[0];
    }
    return (list || []).filter(function (child) { var r = child.getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0; }).slice(0, 7);
  }
  var came = '';
  document.addEventListener('stockbot:pageleaving', function () { came = ''; });
  function arrive() {
    var root = document.getElementById('app-page-content');
    if (!root || came === location.href || still() || root.querySelector('.sbk,[data-page-skeleton]')) return;
    came = location.href;
    if (scrollY > 80) return;   // 回到原本捲到的位置，不要再動一次
    blocks(root).forEach(function (block, i) {
      block.animate([{ opacity: .35, translate: '0 24px' }, { opacity: 1, translate: '0 0' }], { duration: 420, delay: i * 40, easing: OUT, fill: 'backwards' });
    });
  }
  document.addEventListener('stockbot:pagecontentready', arrive);

  window.StockBotDepth = { comet: comet, scrub: scrub, morph: morph, still: still };
})();
