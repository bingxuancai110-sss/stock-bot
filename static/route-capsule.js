/* 全站換頁、換篩選時的呈現：右上角小膠囊＋底部選單外圈的光。
 * 只負責外觀。showPageNavLoader 開始、finishPageNavLoader 結束、failPageNavLoader 沒連上。 */
(function () {
  'use strict';
  if (window.showPageNavLoader) return;
  var SHOW = 160, SLOW = 5000, GONE = 420;
  var active = null, capsule = null, ring = null, timers = [];

  function later(fn, ms) { timers.push(setTimeout(fn, ms)); }
  function stopTimers() { timers.forEach(clearTimeout); timers = []; }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }

  function paint(state, text, buttons) {
    if (!capsule || !capsule.isConnected) {
      capsule = el('div', 'route-capsule');
      document.body.appendChild(capsule);
      void capsule.offsetWidth;
    }
    capsule.dataset.state = state;
    capsule.setAttribute('role', state === 'error' ? 'alert' : 'status');
    var row = el('div', 'route-capsule-row');
    if (state === 'busy' || state === 'slow') {
      // 從「載入中」變「再等一下」時沿用同一組小柱子，跳動才不會斷掉重來。
      var bars = capsule.querySelector('.route-capsule-bars');
      if (!bars) { bars = el('span', 'route-capsule-bars'); bars.setAttribute('aria-hidden', 'true'); for (var i = 0; i < 4; i++) bars.appendChild(el('i')); }
      row.appendChild(bars);
    } else {
      var mark = el('span', 'route-capsule-mark', state === 'done' ? '✓' : ''); mark.setAttribute('aria-hidden', 'true'); row.appendChild(mark);
    }
    row.appendChild(el('span', 'route-capsule-text', text));
    (buttons || []).forEach(function (item) {
      var button = el('button', item[2] || '', item[0]); button.type = 'button'; button.onclick = item[1];
      if (item[3]) button.setAttribute('aria-label', item[3]);
      row.appendChild(button);
    });
    capsule.replaceChildren(row);
    capsule.style.width = Math.min(window.innerWidth - 32, Math.ceil(row.scrollWidth)) + 'px';
    capsule.classList.add('is-on');
    document.body.classList.add('route-capsule-on');
  }
  function retract() {
    if (capsule) {
      var old = capsule; capsule = null;
      document.body.classList.remove('route-capsule-on');
      old.classList.remove('is-on'); old.style.width = '';
      old.removeAttribute('role');
      setTimeout(function () { old.remove(); }, GONE);
    }
  }
  function light(state) {
    if (!state) {
      if (ring) { var old = ring; ring = null; old.classList.remove('is-on'); setTimeout(function () { old.remove(); }, GONE); }
      return;
    }
    // 手機的膠囊外形在選單本身，電腦版的選單是整條，光圍著裡面那排就好。
    var nav = document.querySelector('.app-bottom-nav');
    var host = nav && (parseFloat(getComputedStyle(nav).borderTopLeftRadius) >= 20 ? nav : nav.querySelector('.bottom-inner:not([hidden])'));
    if (!host) return;
    if (!ring || ring.parentElement !== host) {
      if (ring) ring.remove();
      ring = el('span', 'route-ring'); ring.setAttribute('aria-hidden', 'true'); ring.appendChild(el('i'));
      host.appendChild(ring);
      void ring.offsetWidth;
    }
    ring.dataset.state = state; ring.classList.add('is-on');
  }

  window.showPageNavLoader = function (text, cancel) {
    stopTimers();
    var fresh = !active;
    active = {text: text || (active && active.text) || '載入中', cancel: cancel || null, shownAt: active ? active.shownAt : 0};
    var run = active;
    function show() { if (!run.shownAt) run.shownAt = performance.now(); paint('busy', run.text); }
    light('busy');
    if (fresh && !(capsule && capsule.isConnected)) later(show, SHOW); else show();
    later(function () {
      paint('slow', '資料比較多，再等一下', run.cancel ? [['取消', function () { run.cancel(); }]] : []);
    }, SLOW);
  };
  // quiet：取消或離開時直接收起，不打勾。
  window.finishPageNavLoader = function (quiet) {
    if (!active) return;            // 沒連上的訊息留著，等使用者按或換下一頁。
    var run = active; active = null; stopTimers(); light('');
    // 一下就好的不打勾，免得閃一下反而吵。
    if (quiet === true || !run.shownAt || performance.now() - run.shownAt < 500) { retract(); return; }
    paint('done', '好了'); later(retract, 800);
  };
  window.failPageNavLoader = function (message, retry) {
    active = null; stopTimers(); light('error'); later(function () { light(''); }, 1600);
    function close() { stopTimers(); light(''); retract(); }
    var buttons = typeof retry === 'function' ? [['重試', function () { stopTimers(); light(''); retry(); }]] : [];
    buttons.push(['✕', close, 'is-close', '關閉']);
    paint('error', message || '這次沒有連上', buttons);
    later(close, 15000);
  };
})();
