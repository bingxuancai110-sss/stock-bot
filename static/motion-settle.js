/*
 * 原地變高變矮時不要跳。
 * 點了按鈕、切了選單之後，如果有一塊突然長高或縮短，就把那一塊順順拉開或收起，下面的內容跟著移動。
 * 已經有自己高度動畫的、分頁切換的、畫面外的都不管；開了「減少動態效果」就照原本直接變。
 */
(function () {
  'use strict';
  if (window.StockBotSettle) return;
  var OUT = 'cubic-bezier(.22,.8,.26,1)', WATCH = 3000, SMALL = 10;
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  var turn = 0;

  function tall(node) { return node.getClientRects().length ? node.offsetHeight : 0; }

  // 從按下去的地方往外，每一層的鄰居現在多高。
  function measure(from, root) {
    var levels = [];
    for (var node = from.parentElement; node; node = node.parentElement) {
      var kids = Array.prototype.filter.call(node.children, function (kid) { return kid instanceof HTMLElement && !/^(SCRIPT|STYLE|DIALOG|TEMPLATE)$/.test(kid.tagName); });
      if (kids.length <= 80) levels.push([node, new Map(kids.map(function (kid) { return [kid, tall(kid)]; }))]);
      if (node === root) break;
    }
    return levels;
  }

  function busy(node, root) {
    function grows(move) {
      if (move.playState !== 'running' || !move.effect) return false;
      if (move.transitionProperty) return /height|grid|margin|padding/.test(move.transitionProperty);
      return move.effect.getKeyframes().some(function (frame) { return 'height' in frame || 'gridTemplateRows' in frame || 'maxHeight' in frame; });
    }
    if (node.getAnimations({ subtree: true }).some(grows)) return true;
    for (var up = node.parentElement; up && up !== root; up = up.parentElement) if (up.getAnimations().some(grows)) return true;
    return false;
  }

  // 最裡面那一層、真的變了的那幾塊。
  function changed(levels) {
    for (var i = 0; i < levels.length; i++) {
      var node = levels[i][0], old = levels[i][1], found = [];
      if (!node.isConnected) continue;
      Array.prototype.forEach.call(node.children, function (kid) {
        if (!(kid instanceof HTMLElement) || /^(SCRIPT|STYLE|DIALOG|TEMPLATE)$/.test(kid.tagName)) return;
        var was = old.has(kid) ? old.get(kid) : 0, now = tall(kid);
        if (Math.abs(now - was) >= SMALL) found.push([kid, was, now]);
      });
      // 有東西消失 (高度變 0) 或內容換位置，就改看外面這一層整個縮了多少。
      if (found.length && found.every(function (item) { return item[2] > 0; })) return found;
    }
    return [];
  }

  function slide(node, was, now) {
    var box = node.getBoundingClientRect(), style = getComputedStyle(node);
    if (/^(table|inline$|contents)/.test(style.display) || /absolute|fixed/.test(style.position)) return;
    // 上緣已經捲過去、或變動全在畫面下面：動了也看不到。
    if (box.top < -40 || box.top + Math.min(was, now) > innerHeight) return;
    var frames = [
      { height: was + 'px', overflow: 'clip', boxSizing: 'border-box', minHeight: 0 },
      { height: now + 'px', overflow: 'clip', boxSizing: 'border-box', minHeight: 0 }];
    if (!was) { frames[0].opacity = 0; frames[1].opacity = 1; }
    node.animate(frames, { duration: Math.abs(now - was) > 240 ? 280 : 200, easing: OUT });
  }

  function watch(event) {
    var target = event.target;
    if (reduce.matches || document.hidden || !target.closest || !Element.prototype.animate) return;
    var control = target.closest('button,summary,select,label,input,a[href^="#"]');
    var root = control && (control.closest('dialog') || control.closest('#app-page-content'));
    // 分頁切換是整塊換掉，由 motion-travel.js 帶方向。
    if (!root || control.closest('[role="tablist"],.p3-tabs,.etf-subnav,.im-primary-tabs,#wb-tabs,#wb-asset-tabs,.bottom-inner')) { turn++; return; }
    var mine = ++turn, until = performance.now() + WATCH, levels = measure(control, root), page = location.href;
    (function look() {
      if (mine !== turn || performance.now() > until || location.href !== page || !root.isConnected) return;
      var found = changed(levels);
      if (found.length) {
        var fresh = found.filter(function (item) { return !busy(item[0], root); });
        if (fresh.length && fresh.length <= 6) fresh.forEach(function (item) { slide(item[0], item[1], item[2]); });
        // 動畫進行中不再量，結束後從新的樣子重新開始看。
        setTimeout(function () { if (mine === turn && control.isConnected) { levels = measure(control, root); look(); } }, 300);
        return;
      }
      requestAnimationFrame(look);
    })();
  }

  document.addEventListener('click', watch, true);
  document.addEventListener('change', watch, true);
  window.StockBotSettle = true;
})();
