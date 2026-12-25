/*
 * 跟著手指動，和值得慶祝的那一刻。
 * 1. 今日大卡片：手指按到哪，卡片就往哪邊傾，光跟著手指；往下滑時，卡片往後躺下去。
 * 2. 下拉更新：整頁跟著手指被拉下來，放開彈回去，更新完數字和走勢線重播一次。
 * 3. 換頁：標題一個字一個字翻過去；底部的底色像水滴一樣拉長再縮回來。
 * 4. 買賣記帳完成：圈和勾畫出來、彩片散開；關掉後，那一檔在清單裡亮一下。
 * 只動畫面，不改任何數字；都不擋點擊和捲動，開了「減少動態效果」就全部不動。
 */
(function () {
  'use strict';
  if (window.StockBotHand) return;
  var OUT = 'cubic-bezier(.22,.8,.26,1)', SPRING = 'cubic-bezier(.2,1.2,.35,1)';
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  function still() { return reduce.matches || document.hidden || !Element.prototype.animate; }
  function page() { return document.getElementById('app-page-content'); }
  function put(node, name, value) { if (value) node.style.setProperty(name, value, 'important'); else node.style.removeProperty(name); }

  /* ---------- 1. 卡片傾斜 ---------- */
  var CARDS = '#hv2>.hv2-sec.first,.md-entry,#sp-detail .sp-score', DEEP = 'perspective(900px) ';
  var hold = null;
  function lean(event) {
    var r = hold.box, x = (event.clientX - r.left) / r.width - .5, y = (event.clientY - r.top) / r.height - .5;
    x = Math.max(-.5, Math.min(.5, x)); y = Math.max(-.5, Math.min(.5, y));
    hold.to = [-y * 17, x * 22];
    hold.shine.style.setProperty('--x', ((x + .5) * r.width).toFixed(1) + 'px');
    hold.shine.style.setProperty('--y', ((y + .5) * r.height).toFixed(1) + 'px');
  }
  function shineOn(card) {
    var node = document.createElement('i');
    node.className = 'sb-shine'; node.setAttribute('aria-hidden', 'true');
    if (getComputedStyle(card).position === 'static') card.style.position = 'relative';
    card.appendChild(node);
    return node;
  }
  function turned(at) { return DEEP + 'rotateX(' + at[0].toFixed(2) + 'deg) rotateY(' + at[1].toFixed(2) + 'deg)'; }
  document.addEventListener('pointerdown', function (event) {
    var card = event.isPrimary && !still() && event.target.closest && event.target.closest(CARDS);
    if (!card || hold) return;
    var mine = hold = { card: card, box: card.getBoundingClientRect(), now: [0, 0], to: [0, 0], shine: shineOn(card), y: event.clientY };
    lean(event);
    card.style.willChange = 'transform';
    mine.shine.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: OUT, fill: 'forwards' });
    (function follow() {
      if (hold !== mine) return;
      // 每一格追上一部分，手停下來卡片才停，不會一頓一頓。
      mine.now = mine.now.map(function (v, i) { return v + (mine.to[i] - v) * .22; });
      if (scrollY < 4 || !card.matches('.hv2-sec')) put(card, 'transform', turned(mine.now));
      requestAnimationFrame(follow);
    })();
  }, { passive: true, capture: true });
  document.addEventListener('pointermove', function (event) { if (hold && event.isPrimary) lean(event); }, { passive: true, capture: true });
  function letGo() {
    var last = hold;
    hold = null;
    if (!last) return;
    var fade = last.shine.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, easing: OUT, fill: 'forwards' });
    setTimeout(function () { fade.cancel(); last.shine.remove(); }, 200);
    last.card.style.willChange = '';
    put(last.card, 'transform', '');
    recline();
    if (scrollY >= 4 && last.card.matches('.hv2-sec')) return;
    // 放開彈回去，稍微過頭再停。
    last.card.animate([{ transform: turned(last.now) }, { transform: turned([-last.now[0] * .3, -last.now[1] * .3]), offset: .5 }, { transform: turned([0, 0]) }], { duration: 420, easing: OUT, composite: 'replace' });
  }
  ['pointerup', 'pointercancel'].forEach(function (name) { document.addEventListener(name, letGo, { passive: true, capture: true }); });

  /* ---------- 往下滑，大卡片往後躺 ---------- */
  var asked = 0;
  function recline() {
    asked = 0;
    var card = document.querySelector('#hv2>.hv2-sec.first'), head = document.querySelector('.app-header');
    if (!card || (hold && hold.card === card && scrollY < 4)) return;
    if (reduce.matches || innerWidth >= 700) { put(card, 'transform', ''); put(card, 'transform-origin', ''); put(card, 'opacity', ''); return; }
    // 用外框量位置：卡片自己正在轉，量它會越量越歪。
    var top = card.parentElement.getBoundingClientRect().top + card.offsetTop - card.parentElement.offsetTop, edge = head ? Math.max(0, head.getBoundingClientRect().bottom) : 0;
    if (card.offsetParent === card.parentElement) top = card.parentElement.getBoundingClientRect().top + card.offsetTop;
    var p = scrollY < 4 ? 0 : Math.max(0, Math.min(1, (edge - top) / card.offsetHeight));
    put(card, 'transform-origin', p ? '50% 100%' : '');
    put(card, 'transform', p ? DEEP + 'rotateX(' + (p * 34).toFixed(2) + 'deg) scale(' + (1 - p * .1).toFixed(4) + ')' : '');
    put(card, 'opacity', p ? (1 - p * .55).toFixed(3) : '');
  }
  addEventListener('scroll', function () { if (!asked) asked = requestAnimationFrame(recline); }, { passive: true });

  /* ---------- 2. 下拉更新 ---------- */
  // 用 top 不用 transform：頁面裡固定在螢幕上的按鈕 (籌碼泡泡) 才不會跟著跑掉。
  var pulled = 0;
  function pull(distance, settling) {
    var root = page(), title = document.querySelector('.app-header h1'), from = pulled;
    if (!root || still()) { if (root && root.style.top) { root.style.top = root.style.position = ''; } pulled = 0; return; }
    pulled = distance;
    root.style.position = distance ? 'relative' : ''; root.style.top = distance ? distance + 'px' : '';
    if (title) { title.style.transformOrigin = '0 50%'; title.style.scale = distance ? String(1 + Math.min(.16, distance / 640)) : ''; }
    if (!settling || from === distance) return;
    root.animate([{ position: 'relative', top: from + 'px' }, { position: 'relative', top: distance + 'px' }], { duration: 420, easing: SPRING });
    if (title) title.animate([{ scale: String(1 + Math.min(.16, from / 640)) }, { scale: String(1 + Math.min(.16, distance / 640)) }], { duration: 420, easing: SPRING });
  }
  function refreshed() {
    var again = window.StockBotPageAnim;
    if (!again || still()) return;
    ['home', 'positions', 'etf'].forEach(function (kind) { again.replay(kind); });
  }

  /* ---------- 3. 標題翻過去 ---------- */
  var said = '', flips = [];
  function letters(title, text, style, box) {
    var line = document.createElement('span');
    line.className = 'sb-title-flip'; line.setAttribute('aria-hidden', 'true');
    line.style.cssText = 'left:' + box.left + 'px;top:' + box.top + 'px;height:' + box.height + 'px;font:' + style.font + ';line-height:' + box.height + 'px;letter-spacing:' + style.letterSpacing + ';color:' + style.color;
    Array.from(text).slice(0, 14).forEach(function (letter) { var one = document.createElement('span'); one.textContent = letter; line.appendChild(one); });
    document.body.appendChild(line);
    flips.push(line);
    return Array.from(line.children);
  }
  function flip(title) {
    var next = title.textContent.trim(), old = said;
    said = next;
    if (!old || !next || old === next || still()) return;
    flips.splice(0).forEach(function (line) { line.remove(); });
    var range = document.createRange(); range.selectNodeContents(title);
    var box = range.getBoundingClientRect(), style = getComputedStyle(title);
    // 兩行的長標題不翻，免得疊在一起。
    if (!box.height || box.height > parseFloat(style.fontSize) * 1.9 || box.bottom < 0) return;
    letters(title, old, style, box).forEach(function (one, i) {
      one.animate([{ transform: 'none', opacity: 1 }, { transform: 'translateY(-90%) rotateX(80deg)', opacity: 0 }], { duration: 200, delay: i * 20, easing: OUT, fill: 'both' });
    });
    letters(title, next, style, box).forEach(function (one, i) {
      one.animate([{ transform: 'translateY(90%) rotateX(-80deg)', opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 280, delay: 80 + i * 20, easing: SPRING, fill: 'both' });
    });
    var ms = 380 + Math.min(14, next.length) * 20, mine = flips.slice();
    title.animate([{ opacity: 0 }, { opacity: 0 }], { duration: ms });
    // 晚一點點才拿掉，跟真的標題疊一下，中間不會閃一格空白。
    setTimeout(function () { mine.forEach(function (line) { line.remove(); }); }, ms + 60);
  }

  /* ---------- 底部的底色拉長 ---------- */
  document.addEventListener('click', function (event) {
    var link = event.target.closest && event.target.closest('.app-bottom-nav .bottom-inner > a'), cursor = link && document.querySelector('.app-nav-cursor');
    var on = cursor && link.parentElement.querySelector('a.on');
    if (!on || on === link || still()) return;
    // 底色畫在 ::before，拉長的那一邊朝著要去的方向。
    var way = link.offsetLeft > on.offsetLeft ? 1 : -1, wide = Math.min(2.1, 1.45 + Math.abs(link.offsetLeft - on.offsetLeft) / 600), pill = parseFloat(getComputedStyle(cursor, '::before').width) || 56;
    cursor.animate([{ scale: '1 1', translate: '0 0' }, { scale: wide + ' .72', translate: -way * pill * (wide - 1) / 2 + 'px 0', offset: .4 }, { scale: '1 1', translate: '0 0' }],
      { duration: 420, easing: OUT, pseudoElement: '::before' });
  }, true);

  /* ---------- 4. 記帳完成 ---------- */
  function celebrate(mark, buy) {
    if (!mark || still()) return;
    var color = buy ? '#d93a3a' : '#12905e';
    mark.classList.add('is-drawn'); mark.style.setProperty('--sb-mark', color);
    mark.innerHTML = '<svg viewBox="0 0 48 48"><circle cx="24" cy="24" r="21"/><path d="M14.5 24.8l6.6 6.7 12.6-14"/></svg>';
    mark.querySelectorAll('circle,path').forEach(function (stroke, i) {
      var length = stroke.getTotalLength();
      stroke.animate([{ strokeDasharray: '0 ' + length }, { strokeDasharray: length + ' ' + length }], { duration: i ? 280 : 420, delay: i ? 400 : 0, easing: OUT, fill: 'backwards' });
    });
    mark.animate([{ scale: '1' }, { scale: '1.22', offset: .4 }, { scale: '1' }], { duration: 420, delay: 480, easing: OUT });
    var tints = [color, '#f2b63c', '#4f8fd9', color, '#f2b63c', '#7a62d8'];
    for (var i = 0; i < 26; i++) {
      var bit = document.createElement('i'), angle = i / 26 * Math.PI * 2 + (i % 3) * .12, far = 62 + (i * 37 % 5) * 17;
      bit.className = 'sb-bit'; bit.style.background = tints[i % tints.length];
      if (i % 2) bit.style.borderRadius = '50%';
      mark.appendChild(bit);
      var x = Math.cos(angle) * far * 1.25, y = Math.sin(angle) * far;
      bit.animate([
        { transform: 'translate(0,0) scale(.3)', opacity: 0 },
        { transform: 'translate(0,0) scale(1)', opacity: 1, offset: .02, easing: OUT },
        { transform: 'translate(' + x + 'px,' + y + 'px) rotate(' + i * 40 + 'deg)', opacity: 1, offset: .55, easing: 'cubic-bezier(.45,.05,.3,1)' },
        { transform: 'translate(' + x * 1.12 + 'px,' + (y + 62) + 'px) rotate(' + i * 75 + 'deg)', opacity: 0 }], { duration: 1200, delay: 520, fill: 'both' });
    }
    setTimeout(function () { mark.querySelectorAll('.sb-bit').forEach(function (bit) { bit.remove(); }); }, 1800);
  }
  // 剛記帳的那一檔：在畫面上才亮，不自己捲過去。
  function glow(code) {
    var card = code && document.querySelector('[data-position-code="' + CSS.escape(code) + '"]');
    if (!card || still()) return;
    var r = card.getBoundingClientRect();
    if (!r.height || r.top > innerHeight - 80 || r.bottom < 60) return;
    var light = document.createElement('i');
    light.className = 'sb-glow'; light.setAttribute('aria-hidden', 'true');
    if (getComputedStyle(card).position === 'static') card.style.position = 'relative';
    card.appendChild(light);
    light.animate([{ opacity: 0, clipPath: 'inset(0 100% 0 0)' }, { opacity: 1, clipPath: 'inset(0)', offset: .35 }, { opacity: 0, clipPath: 'inset(0)' }], { duration: 1200, easing: OUT });
    card.animate([{ scale: '1' }, { scale: '1.025', offset: .35 }, { scale: '1' }], { duration: 420, easing: OUT });
    setTimeout(function () { light.remove(); }, 1200);
  }

  function start() {
    var title = document.querySelector('.app-header h1');
    if (title) {
      said = title.textContent.trim();
      new MutationObserver(function () { flip(title); }).observe(title, { childList: true, characterData: true, subtree: true });
    }
    recline();
  }
  document.addEventListener('stockbot:pagecontentready', function () { requestAnimationFrame(recline); });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true }); else start();

  window.StockBotHand = { pull: pull, refreshed: refreshed, celebrate: celebrate, glow: glow };
})();
