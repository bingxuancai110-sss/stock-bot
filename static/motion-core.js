/*
 * 全站共用的開關手感。
 * close()：面板從現在的位置滑回去再關；attach()：Esc 也滑回去、抓著上緣可以往下拖，放手時跟著手的速度走。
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

  function close(box, speed) {
    if (!box || !box.open || box.dataset.closing) return;
    if (still(box) || !box.matches(':modal')) { box.close(); return; }
    box.dataset.closing = '1';
    var from = getComputedStyle(box), ms = speed > .9 ? 120 : 200;
    var timing = { duration: ms, easing: OUT, fill: 'forwards' };
    var moves = [box.animate([{ transform: from.transform, opacity: from.opacity }, exitOf(box)], timing)];
    try { moves.push(box.animate([{ opacity: box.style.getPropertyValue('--sb-dim') || 1 }, { opacity: 0 }], Object.assign({ pseudoElement: '::backdrop' }, timing))); } catch (ignore) { /* 舊瀏覽器：背景直接消失 */ }
    // 用計時器收尾：切到別的 App 時動畫可能不會回報結束。
    setTimeout(function () {
      delete box.dataset.closing;
      box.style.transform = box.style.transition = '';
      if (box.open) box.close();
      box.style.removeProperty('--sb-dim');
      moves.forEach(function (move) { move.cancel(); });
    }, ms);
  }

  function attach(box, handle) {
    if (!box || box.dataset.motionReady) return;
    box.dataset.motionReady = '1';
    box.addEventListener('cancel', function (e) { if (e.target === box) { e.preventDefault(); close(box); } });
    if (!handle) return;
    handle.style.touchAction = 'none';
    var start = null, path = [];
    // 後面那一頁跟著手指靠近 (motion-depth.js)。
    function tell(share) {
      box.style.setProperty('--sb-dim', String(1 - share * .85));
      document.dispatchEvent(new CustomEvent('stockbot:sheetdrag', { detail: { box: box, share: share } }));
    }
    function drop() { start = null; box.style.transition = ''; box.style.transform = ''; tell(0); }
    handle.addEventListener('touchstart', function (e) {
      if (e.touches.length !== 1 || box.dataset.closing) return;
      start = e.touches[0].clientY; path = [[e.timeStamp, start]];
      box.style.transition = 'none';
    }, { passive: true });
    handle.addEventListener('touchmove', function (e) {
      if (start === null) return;
      var y = e.touches[0].clientY;
      path = path.filter(function (p) { return e.timeStamp - p[0] < 90; }).concat([[e.timeStamp, y]]);
      box.style.transform = 'translateY(' + Math.max(0, y - start) + 'px)';
      tell(Math.min(1, Math.max(0, y - start) / Math.max(1, box.offsetHeight)));
    }, { passive: true });
    handle.addEventListener('touchend', function (e) {
      if (start === null) return;
      var y = e.changedTouches[0].clientY, moved = Math.max(0, y - start), first = path[0];
      var speed = e.timeStamp - path[path.length - 1][0] > 90 ? 0 : (y - first[1]) / Math.max(1, e.timeStamp - first[0]);
      if (speed > -.1 && (moved > Math.min(120, box.offsetHeight * .28) || (moved > 24 && speed > .4))) {
        start = null; close(box, speed); return;
      }
      drop();
      if (moved && !still(box)) box.animate([{ transform: 'translateY(' + moved + 'px)' }, { transform: 'none' }], { duration: 280, easing: OUT });
    });
    handle.addEventListener('touchcancel', drop);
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
