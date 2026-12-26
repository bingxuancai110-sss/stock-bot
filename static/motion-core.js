/*
 * 全站共用的開關手感。
 * close()：面板從現在的位置滑回去再關；attach()：Esc 也滑回去、內容在最上面時抓哪裡往下拖都可以，放手時接著手的速度走。
 * reveal()：展開、收起時把下面的內容順順推開，不是整塊跳過去。
 * 時間只用 120／200／280／420 毫秒，曲線只用下面三種 (tests/test_motion_core.py 會查)。
 */
(function () {
  'use strict';
  if (window.StockBotMotion) return;
  var OUT = 'cubic-bezier(.22,.8,.26,1)';
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  function still(node) { return reduce.matches || !node.animate; }

  // 貼著右邊的往右收，貼著下緣的往下收，浮在中間的淡出。
  function exitOf(box) {
    var r = box.getBoundingClientRect();
    if (r.left > 1 && r.right >= innerWidth - 2 && r.height >= innerHeight - 2) return { transform: 'translateX(100%)' };
    if (r.bottom >= innerHeight - 2) return { transform: 'translateY(100%)' };
    return { transform: 'translateY(8px)', opacity: 0 };
  }

  // 彈簧：從 from 用 speed (像素／毫秒) 出發到 to，先算好每一格再交給瀏覽器播，忙的時候也不會卡。
  function spring(from, to, speed, stiff, stop) {
    var a = from - to, b = speed + stiff * a, out = [from];
    for (var t = 1000 / 60; t < 700; t += 1000 / 60) {
      var x = to + (a + b * t) * Math.exp(-stiff * t);
      if (stop(x)) break;
      out.push(x);
    }
    return out;
  }
  function dim(share) { return 1 - Math.min(1, Math.max(0, share)) * .85; }
  function lowered(box) { var m = getComputedStyle(box).transform; return m === 'none' ? 0 : new DOMMatrixReadOnly(m).m42; }

  function slide(box, path, height, last) {
    var timing = { duration: Math.max(1, path.length * 1000 / 60), easing: 'linear', fill: 'forwards' }, from = path[0], moves;
    path = path.concat(last);
    moves = [box.animate(path.map(function (y) { return { transform: 'translateY(' + y.toFixed(1) + 'px)' }; }), timing)];
    try { moves.push(box.animate(path.map(function (y) { return { opacity: last ? dim(from / height) * (height - y) / Math.max(1, height - from) : dim(y / height) }; }), Object.assign({ pseudoElement: '::backdrop' }, timing))); } catch (ignore) { /* 舊瀏覽器：背景直接換 */ }
    return moves;
  }

  function close(box, speed) {
    if (!box || !box.open || box.dataset.closing) return;
    if (still(box) || !box.matches(':modal')) { box.close(); return; }
    var from = getComputedStyle(box), exit = exitOf(box), moves, ms;
    var y = lowered(box), height = box.offsetHeight;
    box.dataset.closing = '1';
    if (exit.transform === 'translateY(100%)') {
      var path = spring(y, height + 40, Math.min(4, Math.max(0, speed || 0)), .013, function (x) { return x >= height; });
      ms = path.length * 1000 / 60;
      moves = slide(box, path, height, height);
    } else {
      ms = 200;
      var timing = { duration: ms, easing: OUT, fill: 'forwards' };
      moves = [box.animate([{ transform: from.transform, opacity: from.opacity }, exit], timing)];
      try { moves.push(box.animate([{ opacity: 1 }, { opacity: 0 }], Object.assign({ pseudoElement: '::backdrop' }, timing))); } catch (ignore) { /* 舊瀏覽器：背景直接消失 */ }
    }
    // 用計時器收尾：切到別的 App 時動畫可能不會回報結束。
    setTimeout(function () {
      delete box.dataset.closing;
      box.style.transform = box.style.transition = '';
      if (box.open) box.close();
      box.style.removeProperty('--sb-dim');
      moves.forEach(function (move) { move.cancel(); });
    }, ms);
  }

  // 手指下面有還能往上捲的內容，或正在打字，就讓它照常捲動。
  function busyUnder(event, box) {
    return event.composedPath().some(function (node) {
      if (node.nodeType !== 1) return false;
      if (node.matches('textarea,select,input:not([type=checkbox]):not([type=radio]):not([type=button])')) return true;
      return (node === box || box.contains(node) || node.getRootNode() !== document) && node.scrollTop > 0;
    });
  }

  // headOnly：只有上緣能拖 (填資料的表單，免得捲到一半整張收掉)。
  function attach(box, handle, headOnly) {
    if (!box || box.dataset.motionReady) return;
    box.dataset.motionReady = '1';
    box.addEventListener('cancel', function (e) { if (e.target === box) { e.preventDefault(); close(box); } });
    if (!handle) return;
    handle.style.touchAction = 'none';
    var start = null, held = false, base = 0, y = 0, height = 1, path = [], frame = 0, coming = [], shade = null;
    // 後面那一頁跟著手指靠近 (motion-depth.js)。
    function tell(share) { document.dispatchEvent(new CustomEvent('stockbot:sheetdrag', { detail: { box: box, share: share } })); }
    function paint() {
      frame = 0;
      box.style.transform = 'translateY(' + y + 'px)';
      if (shade) shade.currentTime = Math.min(999, y / height * 1000); else box.style.setProperty('--sb-dim', String(dim(y / height)));
      tell(Math.min(1, y / height));
    }
    function clear() {
      cancelAnimationFrame(frame); frame = 0;
      if (shade) { shade.cancel(); shade = null; }
      box.style.removeProperty('--sb-dim');
    }
    function grab(e) {
      held = true; height = Math.max(1, box.offsetHeight);
      // 還在打開或彈回去的路上也抓得住，從現在的位置接手。
      base = Math.max(0, lowered(box));
      coming.forEach(function (move) { move.cancel(); }); coming = [];
      box.getAnimations().forEach(function (move) { try { move.finish(); } catch (ignore) { /* 不會停的動畫不管它 */ } });
      box.style.transition = 'none';
      try { shade = box.animate([{ opacity: 1 }, { opacity: dim(1) }], { duration: 1000, fill: 'forwards', pseudoElement: '::backdrop' }); shade.pause(); } catch (ignore) { shade = null; }
      start = from.y;
      // 按住圖看價格的那條線、按下去的效果都先收掉。
      if (e.target.isConnected) e.target.dispatchEvent(new PointerEvent('pointercancel', { bubbles: true, composed: true }));
    }
    function back(speed) {
      var from = y; clear(); y = 0;
      box.style.transform = '';
      if (from < 1 || still(box)) { box.style.transition = ''; tell(0); return; }
      var moves = coming = slide(box, spring(from, 0, speed, .02, function (x) { return x < .5; }), height, 0);
      tell(0);
      moves[0].onfinish = function () { if (coming !== moves) return; coming = []; moves.forEach(function (move) { move.cancel(); }); box.style.transition = ''; };
    }
    box.addEventListener('close', function () { if (held) { held = false; from = null; y = 0; clear(); box.style.transform = box.style.transition = ''; } });
    var from = null;
    box.addEventListener('touchstart', function (e) {
      if (held) { if (e.touches.length > 1) { held = false; start = from = null; back(0); } return; }
      from = null;
      if (e.touches.length !== 1 || box.dataset.closing) return;
      var head = e.composedPath().indexOf(handle) >= 0;
      if (!head && (headOnly || busyUnder(e, box))) return;
      var t = e.touches[0];
      from = { x: t.clientX, y: t.clientY, at: e.timeStamp, chart: !head && !!e.target.closest('[data-scrub]') };
      path = [[e.timeStamp, t.clientY]];
    }, { passive: true });
    box.addEventListener('touchmove', function (e) {
      if (!from || e.touches.length !== 1) return;
      var t = e.touches[0], down = t.clientY - from.y, side = Math.abs(t.clientX - from.x);
      if (!held) {
        if (!down && !side) return;
        // 往上是捲內容，往旁邊是看圖；在圖上按住一會兒才動，也是在看圖。
        if (!e.cancelable || down <= 0 || side > down || (from.chart && e.timeStamp - from.at > 250)) { from = null; return; }
        grab(e);
      }
      e.preventDefault();
      path = path.filter(function (p) { return e.timeStamp - p[0] < 90; }).concat([[e.timeStamp, t.clientY]]);
      y = Math.max(0, base + t.clientY - start);
      if (!frame) frame = requestAnimationFrame(paint);
    }, { passive: false });
    box.addEventListener('touchend', function (e) {
      from = null;
      if (!held) return;
      held = false; start = null;
      var last = path[path.length - 1], first = path[0];
      var speed = e.timeStamp - last[0] > 90 ? 0 : (last[1] - first[1]) / Math.max(8, last[0] - first[0]);
      if (speed > -.1 && (y > Math.min(90, height * .22) || (y > 12 && speed > .3))) {
        box.style.transform = 'translateY(' + y + 'px)';
        close(box, speed); y = 0; clear();
        return;
      }
      back(Math.max(-3, Math.min(3, speed)));
    });
    box.addEventListener('touchcancel', function () { from = null; if (held) { held = false; start = null; back(0); } });
  }

  var running = new WeakMap();
  function reveal(node, show) {
    var old = running.get(node), start = node.hidden ? 0 : node.offsetHeight;
    if (old) old.cancel();
    if (still(node)) { node.hidden = !show; return; }
    node.hidden = false;
    var end = show ? node.offsetHeight : 0;
    var move = node.animate([
      { height: start + 'px', opacity: start ? 1 : 0, overflow: 'hidden' },
      { height: end + 'px', opacity: show ? 1 : 0, overflow: 'hidden' }], { duration: 200, easing: OUT, fill: 'forwards' });
    running.set(node, move);
    move.onfinish = function () {
      if (running.get(node) !== move) return;
      running.delete(node);
      if (!show) node.hidden = true;
      move.cancel();
    };
  }

  window.StockBotMotion = { close: close, attach: attach, reveal: reveal };
})();
