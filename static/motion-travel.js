/*
 * 移動有方向。
 * 1. 分頁切換：底線或底色從舊的滑到新的，內容往同一個方向靠過來。
 * 2. 從清單點進個股概況：那一列的股名和股價移到新頁標題的位置。
 * 都只動畫面，不擋點擊；沒有對應的元素、或開了「減少動態效果」就照原本直接切。
 */
(function () {
  'use strict';
  if (window.StockBotTravel) return;
  window.StockBotTravel = true;
  var OUT = 'cubic-bezier(.22,.8,.26,1)';
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  function still() { return reduce.matches || document.hidden || !Element.prototype.animate; }
  function visible(node) { return node.getClientRects().length > 0; }

  /* ---------- 分頁 ---------- */
  var ON = '[aria-selected="true"],[aria-current="page"],[aria-pressed="true"],.on';
  // 用 <label> 做的選項，選中與否要看它對應的那顆 radio。
  function chosen(tab) { return tab.matches(ON) || !!(tab.control && tab.control.checked); }
  function after(group) { return Array.prototype.slice.call(group.parentElement.children).filter(function (n) { return group.compareDocumentPosition(n) & 4; }); }
  function all(selector) { return function () { return Array.prototype.slice.call(document.querySelectorAll(selector)); }; }
  var TABS = 'a,button,label';
  var GROUPS = [
    ['#portfolio-v2 .p3-tabs', all('#portfolio-v2 [data-p2-panel]')],
    ['.p3-chart-tabs', null],
    ['#wb-tabs', all('#wb-table')],
    ['.etf-subnav', all('#app-page-content > *')],
    ['.im-primary-tabs', all('[data-im-active-panel]')],
    ['.hr-tabs', after],
    ['#rankTabs', null],
    ['.sw-sizes', null], ['.p2-filter-tabs', null],
    ['.active-etf-panels', null], ['.lookup-view-switch', null], ['.lookup-range', null], ['.signal-segments', null]
  ];

  function look(group) {
    var tabs = Array.prototype.slice.call(group.querySelectorAll(TABS)).filter(visible);
    var on = tabs.filter(chosen)[0];
    if (!on) return null;
    var frame = group.getBoundingClientRect(), box = on.getBoundingClientRect();
    return { on: on, name: on.textContent.trim(), at: tabs.indexOf(on),
      left: box.left - frame.left + group.scrollLeft - group.clientLeft, top: box.top - frame.top + group.scrollTop - group.clientTop, width: box.width, height: box.height };
  }

  function glide(group, from, to) {
    var timing = { duration: 200, easing: OUT }, dx = from.left - to.left, dy = from.top - to.top;
    // 換色過程會讓讀到的底色是半路的顏色，先停掉。
    var tabs = Array.prototype.slice.call(group.querySelectorAll(TABS)).filter(function (tab) { return !tab.style.transition; });
    tabs.forEach(function (tab) { tab.style.setProperty('transition', 'none', 'important'); });
    setTimeout(function () { tabs.forEach(function (tab) { tab.style.removeProperty('transition'); }); }, timing.duration + 60);
    if (getComputedStyle(to.on, '::after').content !== 'none') {
      to.on.animate([{ transform: 'translateX(' + (dx + (from.width - to.width) / 2) + 'px) scaleX(' + from.width / to.width + ')' }, { transform: 'none' }],
        Object.assign({ pseudoElement: '::after' }, timing));
      return;
    }
    var style = getComputedStyle(to.on), mark = document.createElement('span');
    mark.setAttribute('aria-hidden', 'true');
    mark.style.cssText = 'position:absolute;z-index:-1;margin:0;padding:0;pointer-events:none;left:' + to.left + 'px;top:' + to.top + 'px;width:' + to.width + 'px;height:' + to.height + 'px;border-radius:' + style.borderRadius + ';background:' + style.backgroundColor + ';box-shadow:' + style.boxShadow;
    // 滑動途中先藏起新分頁自己的底色，到了再還給它。
    var hold = [['background-color', 'transparent'], ['box-shadow', 'none']];
    var kept = hold.map(function (rule) { return [rule[0], to.on.style.getPropertyValue(rule[0]), to.on.style.getPropertyPriority(rule[0])]; });
    var position = group.style.position, isolation = group.style.isolation;
    if (getComputedStyle(group).position === 'static') group.style.position = 'relative';
    group.style.isolation = 'isolate';
    hold.forEach(function (rule) { to.on.style.setProperty(rule[0], rule[1], 'important'); });
    group.appendChild(mark);
    mark.animate([{ transform: 'translate(' + dx + 'px,' + dy + 'px)', width: from.width + 'px' }, { transform: 'none', width: to.width + 'px' }], timing);
    setTimeout(function () {
      mark.remove();
      group.style.position = position; group.style.isolation = isolation;
      kept.forEach(function (rule) { if (rule[1]) to.on.style.setProperty(rule[0], rule[1], rule[2]); else to.on.style.removeProperty(rule[0]); });
    }, timing.duration);
  }

  var turn = 0;
  document.addEventListener('click', function (event) {
    if (still() || !event.target.closest || event.metaKey || event.ctrlKey) return;
    var rule = GROUPS.filter(function (item) { return event.target.closest(item[0]); })[0];
    var home = rule && event.target.closest(rule[0]), before = home && event.target.closest(TABS) && look(home);
    if (!before) return;
    var mine = ++turn, until = performance.now() + 5000;
    // 有的分頁當場切，有的要等伺服器；選中的那顆真的換了才開始動。
    (function wait() {
      if (mine !== turn || performance.now() > until) return;
      var group = home.isConnected && visible(home) ? home : Array.prototype.filter.call(document.querySelectorAll(rule[0]), visible)[0], now = group && look(group);
      if (!now) return;
      if (now.name === before.name || now.at === before.at) { requestAnimationFrame(wait); return; }
      glide(group, before, now);
      var x = now.at > before.at ? 14 : -14;
      (rule[1] ? rule[1](group) : []).filter(visible).forEach(function (pane) {
        pane.animate([{ opacity: .5, transform: 'translateX(' + x + 'px)' }, { opacity: 1, transform: 'none' }], { duration: 200, easing: OUT });
      });
    })();
  }, true);

  /* ---------- 從清單飛到個股概況 ---------- */
  var row = null, taken = null, code = '';
  document.addEventListener('click', function (event) {
    var link = event.target.closest && event.target.closest('a[href*="/web/stock-analysis"]');
    row = link && !still() ? link.closest('dialog,article,li,tr,.position-card') || link : null;
    code = row ? new URL(link.href).searchParams.get('code') || '' : '';
    taken = row && words(row);
  }, true);

  function words(node) {
    var out = [], walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT), text;
    while ((text = walk.nextNode())) {
      var value = text.data.trim(), range = document.createRange();
      if (!value || out.length > 40) continue;
      range.selectNodeContents(text);
      var box = range.getBoundingClientRect(), style = getComputedStyle(text.parentElement);
      if (box.width && box.bottom > 0 && box.top < innerHeight) out.push({ text: value, left: box.left, top: box.top, height: box.height, size: parseFloat(style.fontSize), color: style.color });
    }
    return out;
  }
  document.addEventListener('stockbot:pageleaving', function () {
    taken = row && row.isConnected ? words(row) : null;
    row = null;
  });
  // 內容還沒回來、先放骨架時：股名立刻移到新頁標題的位置等著。
  document.addEventListener('stockbot:skeleton', function (event) {
    var from = taken, slot = event.detail.querySelector('.sbk-name');
    taken = row = null;
    if (!from || !slot || still()) return;
    // 要確定這一塊真的是一檔股票：有代號或價格，第一段文字才當股名。
    if (!from.some(function (w) { return w.text === code || /^\d[\d,]*\.?\d*$/.test(w.text); })) return;
    var start = from.filter(function (w) { return !/^[\d▲▼+\-−.,%\s]+$/.test(w.text); })[0];
    if (!start || start.text.length > 8 || /[，。、：›\s]|個股|概況|分析/.test(start.text)) return;
    slot.textContent = start.text; slot.hidden = false;
    fly(slot, slot.firstChild, start, 0);
  });

  function fly(target, node, from, lift) {
    var range = document.createRange(); range.selectNodeContents(node);
    var to = range.getBoundingClientRect(), style = getComputedStyle(target);
    if (!to.width || to.top > innerHeight) return;
    var ghost = document.createElement('span'), top = to.top - lift;
    ghost.setAttribute('aria-hidden', 'true');
    ghost.textContent = node.data.trim();
    ghost.style.cssText = 'position:fixed;z-index:900;margin:0;pointer-events:none;white-space:nowrap;transform-origin:0 0;left:' + to.left + 'px;top:' + top + 'px;font-family:' + style.fontFamily.replace(/"/g, "'") + ';font-size:' + style.fontSize + ';font-weight:' + style.fontWeight + ';font-variant-numeric:' + style.fontVariantNumeric + ';letter-spacing:' + style.letterSpacing + ';line-height:' + to.height + 'px;color:' + style.color;
    document.body.appendChild(ghost);
    target.animate([{ opacity: 0 }, { opacity: 0 }], { duration: 280 });
    ghost.animate([
      { transform: 'translate(' + (from.left - to.left) + 'px,' + (from.top - top) + 'px) scale(' + from.size / parseFloat(style.fontSize) + ')', color: from.color },
      { transform: 'none', color: style.color }], { duration: 280, easing: OUT });
    setTimeout(function () { ghost.remove(); }, 280);
  }

  document.addEventListener('stockbot:pagecontentready', function () {
    var from = taken; taken = null;
    if (!from || !from.length || still()) return;
    // 等捲動位置歸零、換頁動畫開始後再量，才會停在正確的位置。
    requestAnimationFrame(function () {
      var title = document.querySelector('#sp-detail .wbk-head h3'), price = document.querySelector('#sp-detail .wbk-price b');
      if (!title || !title.firstChild) return;
      var shift = getComputedStyle(document.getElementById('app-page-content')).transform, lift = shift === 'none' ? 0 : new DOMMatrix(shift).m42;
      var name = title.firstChild.data.trim(), start = from.filter(function (w) { return w.text === name; })[0];
      if (!start) return;
      fly(title, title.firstChild, start, lift);
      var cost = price && price.firstChild && from.filter(function (w) { return w.text.replace(/,/g, '') === price.textContent.trim().replace(/,/g, ''); })[0];
      if (cost) fly(price, price.firstChild, cost, lift);
    });
  });
})();
