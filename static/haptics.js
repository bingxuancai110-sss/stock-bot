/* 觸覺回饋：點按鈕時手機輕震一下，可在「更多」頁選「關閉／精簡／完整」。
 *
 * iPhone：Safari 沒有 navigator.vibrate，用程式去切開關也不會震（實機測過）；
 * 只有「手指真的拨到」Safari 內建的 <input type="checkbox" switch> 才會有系統觸感，
 * 而且只有一種強度。所以在每個目標按鈕上蓋一個幾乎透明的原生開關：手指點按鈕時
 * 其實拨到開關（手機震），再把這次點擊轉給底下的按鈕，按鈕照原本的功能運作。
 * 模式只決定「哪些按鈕要蓋開關」。
 *
 * Android：直接用 navigator.vibrate，精簡比完整震得稍重一點（只剩重要操作）。
 * 頁面要加新的觸覺按鈕：在元素上加 data-haptic（完整模式才震）。
 *
 * 模式存在這台裝置（localStorage），預設「完整」。
 */
(function () {
  'use strict';
  if (window.__stockbotHaptics) return;
  window.__stockbotHaptics = true;

  var KEY = 'stockbot-haptics';
  var MODES = ['off', 'lite', 'full'];
  var LABELS = { off: '關閉', lite: '精簡', full: '完整' };
  var NOTES = {
    off: '都不震動。',
    lite: '只有重要操作會震：交易送出、買進賣出、加入自選、通知開關。',
    full: '所有按鈕、展開鈕、分頁與站內連結都會震。'
  };

  // 精簡：會改資料或送出的動作。
  var LITE = [
    '[data-push-enable]',
    '[data-push-test]',
    '[data-push-resend]',
    'form[action^="/web/watchlist"] button[type="submit"]',
    '[data-p2-buy]',
    '[data-p2-sell]',
    'form[action^="/web/positions"] button[type="submit"]'
  ].join(',');
  // 完整：再加上瀏覽時常點的分頁與切換。
  var CURATED = LITE + ',' + [
    '[data-haptic]',
    '.app-bottom-nav a',
    '.app-notice-link',
    '[role="tab"]',
    '.tabs button',
    '.wb-tabs button',
    '.wb-asset-tabs button',
    '.portfolio-trend-tab',
    '.chips-chart-tab',
    '#historyTabs button',
    '[data-allocation-select]',
    '[data-allocation-reset]'
  ].join(',');
  // 其餘所有按鈕、展開鈕與站內連結（外部連結、下載、另開分頁除外）。
  var BROAD = [
    'button:not([disabled])',
    'summary',
    '[role="button"]',
    'a[href]:not([target="_blank"]):not([download]):not([href^="http"]):not([href^="mailto:"]):not([href^="tel:"])'
  ].join(',');
  var FULL = CURATED + ',' + BROAD;
  // iPhone 的原生開關可以「拖」：手指按在開關上滑動時是在拖開關，頁面不會捲動。
  // 所以 BROAD 只蓋小按鈕；卡片、整列連結、展開列這類大區塊不蓋（Android 照樣震）。
  function tooBig(el) { return !el.matches(CURATED) && !el.matches(ALWAYS) && !small(el); }
  function small(el) {
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.height <= 52 && r.width * r.height <= 12000;
  }
  // 這些地方不蓋開關：圖表上的拖曳與讀值、下拉更新、明確標示不要震的元素、SVG 內的圖形。
  // 長清單裡一列一列的股票連結不蓋開關：手指常常就是放在那些字上開始滑，
  // 蓋了開關會擋住捲動，還會被當成點擊（滑一滑就跳到看盤頁）。
  var LIST_LINKS = 'a.nr-go,a.nr-link,.im-rotation-callouts a,' +
    '.notice-rotation-ranks a,.notice-etf-reports a';
  // 排行榜的走勢圖（線圖與下方每位使用者的顯示切換鈕）不蓋開關：蓋了之後 iPhone 上
  // 點使用者名稱變成要「長按」才切換線條，也會擋到圖上的讀值手勢。
  var CHARTS = '[data-rank-chart],.rank-chart-panel,.leaderboard-chart-toggle';
  var SKIP = '.sb-ptr,.ui-chart-readout,[data-no-haptic],[data-haptic="none"],[data-v2-trend],svg,' + CHARTS + ',' + LIST_LINKS;
  function skipped(el) { return !!el.closest(SKIP) && !el.matches(ALWAYS); }
  // 模式選擇按鈕本身永遠會震，選的當下就能感覺差別。
  var ALWAYS = '[data-hx-mode]';

  function mode() {
    var saved = null;
    try { saved = localStorage.getItem(KEY); } catch (ignore) {}
    return MODES.indexOf(saved) >= 0 ? saved : 'full';
  }
  function targets(current) {
    return current === 'off' ? ALWAYS : (current === 'lite' ? LITE : FULL) + ',' + ALWAYS;
  }

  var ua = navigator.userAgent || '';
  var isIOS = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);

  window.StockBotHaptics = {
    mode: mode,
    setMode: function (next) {
      if (MODES.indexOf(next) < 0) return;
      try { localStorage.setItem(KEY, next); } catch (ignore) {}
      rescan();
      document.dispatchEvent(new CustomEvent('stockbot:hapticsmode', { detail: { mode: next } }));
    }
  };

  /* ---- 通知台的設定卡 --------------------------------------------------- */
  var cardStyle = document.createElement('style');
  cardStyle.textContent =
    '.hx-card{margin:14px 0 0;padding:16px;border:1px solid var(--rule,#D9E3EC);border-radius:16px;background:var(--st-surface,#fff);color:var(--ink,#172B40)}' +
    '.hx-card h3{margin:0 0 2px;font-size:15px;font-weight:750}' +
    '.hx-card p{margin:0;font-size:12px;line-height:1.5;color:var(--ink-soft,#52697E)}' +
    '.hx-seg{position:relative;display:grid;grid-template-columns:repeat(3,1fr);margin:12px 0 8px;padding:3px;border-radius:12px;background:rgb(120 140 160 / .14)}' +
    '.hx-seg::before{content:"";position:absolute;top:3px;bottom:3px;left:3px;width:calc((100% - 6px) / 3);border-radius:9px;background:var(--st-surface,#fff);' +
    'box-shadow:0 1px 3px rgb(20 40 60 / .16);transform:translateX(calc(var(--hx-i,2) * 100%));transition:transform .2s cubic-bezier(.2,1.2,.35,1)}' +
    '.hx-seg button{position:relative;z-index:1;min-height:36px;border:0;background:none;font:inherit;font-size:14px;font-weight:650;color:var(--ink-soft,#52697E);border-radius:9px}' +
    '.hx-seg button[aria-pressed="true"]{color:var(--ink,#172B40)}' +
    ':root[data-ui-theme="night"] .hx-seg::before{background:#2a3a4c}' +
    '@media (prefers-reduced-motion:reduce){.hx-seg::before{transition:none}}';
  document.head.appendChild(cardStyle);

  function paintCard(card) {
    var current = mode();
    card.querySelector('.hx-seg').style.setProperty('--hx-i', String(MODES.indexOf(current)));
    Array.prototype.forEach.call(card.querySelectorAll('[data-hx-mode]'), function (button) {
      button.setAttribute('aria-pressed', button.dataset.hxMode === current ? 'true' : 'false');
    });
    card.querySelector('[data-hx-note]').textContent = NOTES[current] +
      (isIOS ? ' iPhone 只有一種震動強度。' : '');
  }

  function ensureCard() {
    // 設定放在「更多」頁的觸覺回饋區（#haptics-slot），不再擠在通知台的通知列表上方。
    var slot = document.getElementById('haptics-slot');
    if (!slot || document.getElementById('haptics-settings-card')) return;
    var card = document.createElement('section');
    card.className = 'hx-card';
    card.id = 'haptics-settings-card';
    card.innerHTML = '<h3>觸覺回饋</h3><p>點按鈕時手機輕震一下。只影響這台裝置。</p>' +
      '<div class="hx-seg" role="group" aria-label="觸覺回饋">' +
      MODES.map(function (m) { return '<button type="button" data-hx-mode="' + m + '">' + LABELS[m] + '</button>'; }).join('') +
      '</div><p data-hx-note aria-live="polite"></p>';
    card.addEventListener('click', function (event) {
      var button = event.target.closest('[data-hx-mode]');
      if (!button) return;
      window.StockBotHaptics.setMode(button.dataset.hxMode);
      paintCard(card);
    });
    slot.appendChild(card);
    paintCard(card);
  }

  /* ---- Android：navigator.vibrate ------------------------------------- */
  if (!isIOS && typeof navigator.vibrate === 'function') {
    document.addEventListener('click', function (event) {
      if (!event.isTrusted || !event.target.closest) return;
      var current = mode();
      var el = event.target.closest(targets(current) + (current === 'off' ? '' : ',.push-switch-input,label.push-row'));
      if (el && !el.disabled && !skipped(el)) {
        try { navigator.vibrate(current === 'lite' ? 16 : 12); } catch (ignore) {}
      }
    }, true);
  }

  /* ---- iPhone：透明原生開關 --------------------------------------------- */
  if (isIOS) {
    var style = document.createElement('style');
    style.textContent =
      '.hx-host{position:relative}' +
      'input.hx-cover{position:absolute!important;left:0!important;top:0!important;right:auto!important;bottom:auto!important;' +
      'width:100%!important;height:100%!important;min-width:0!important;min-height:0!important;max-width:none!important;' +
      'margin:0!important;padding:0!important;border:0!important;opacity:.02!important;z-index:3!important;' +
      'cursor:pointer;-webkit-tap-highlight-color:transparent;box-shadow:none!important;transform:none!important}';
    document.head.appendChild(style);
  }

  /* ---- 拖曳時一格一格震 ------------------------------------------------- *
   * 除了點按，手指把原生開關「拖過中線」時 iPhone 也會震一下。拖曳時讓一個很寬的透明開關
   * 跟著手指，需要震的時候把它換到手指的另一邊，手指下一次移動就越過中線。
   * 手指按下 0.2 秒後系統才開始追蹤，所以一開始滑太快的那幾格不會震。
   * 做法參考 MIT 授權的 vibration (github.com/ilyassesalama/vibration)。
   * 兩種來源：底部選單每格原本就蓋著的開關，以及 dragSurface() 蓋上去的專用開關。 */
  var WIDE = 4000, HOLD = 250, dragging = null, surfaces = new WeakMap(), lastTick = 0;
  function put(name, value) { dragging.sw.style.setProperty(name, value, 'important'); }
  function follow() {
    var box = dragging.box.getBoundingClientRect(), scale = box.width / dragging.box.offsetWidth || 1;
    put('left', ((dragging.x - box.left) / scale - WIDE * (dragging.side ? .75 : .25)) + 'px');
    put('width', WIDE + 'px');
    void dragging.sw.offsetWidth;   // 開關處理觸控時會馬上讀位置
  }
  function tick() {
    if (mode() !== 'full') return;
    var now = performance.now();
    if (now - lastTick < 40) return;
    if (!isIOS) {
      if (typeof navigator.vibrate === 'function') { lastTick = now; try { navigator.vibrate(8); } catch (ignore) {} }
      return;
    }
    if (!dragging || now - dragging.at < HOLD) return;
    lastTick = now;
    dragging.wanted = true;
  }
  // scroll：上下滑時放掉，讓頁面照常捲動 (左右拖的滑桿用)。
  function dragSurface(el, scroll) {
    if (!isIOS || mode() !== 'full') return null;
    var host = document.createElement('span'), sw = document.createElement('input');
    host.setAttribute('aria-hidden', 'true');
    host.style.cssText = 'all:initial;position:absolute;inset:' + (scroll ? '0 -8px' : '-10px -16px') + ';display:block;overflow:hidden;z-index:2;touch-action:' + (scroll ? 'pan-y' : 'none') + ';pointer-events:auto;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;-webkit-tap-highlight-color:transparent';
    sw.type = 'checkbox'; sw.setAttribute('switch', ''); sw.tabIndex = -1;
    sw.style.cssText = 'position:absolute;left:0;top:0;width:100%;height:100%;margin:0;opacity:0';
    host.attachShadow({ mode: 'closed' }).appendChild(sw);
    surfaces.set(host, { sw: sw, scroll: !!scroll });
    el.appendChild(host);
    return host;
  }
  if (isIOS) {
    var quiet = { capture: true, passive: true };
    window.addEventListener('touchstart', function (event) {
      var el = event.composedPath()[0], own = surfaces.get(el), sw = own && own.sw, nav = !sw && el.matches && el.matches('.app-bottom-nav .hx-cover');
      if (dragging || event.touches.length !== 1 || !(sw || nav)) return;
      dragging = { sw: sw || el, box: sw ? el : el.parentNode, from: el, x: event.touches[0].clientX, x0: event.touches[0].clientX, y0: event.touches[0].clientY, scroll: own && own.scroll, at: performance.now(), side: 0, wanted: false, wide: false, old: (sw || el).style.cssText };
    }, quiet);
    window.addEventListener('touchmove', function (event) {
      if (!dragging || event.composedPath()[0] !== dragging.from) return;
      dragging.x = event.touches[0].clientX;
      if (dragging.scroll) {
        var side = Math.abs(dragging.x - dragging.x0), down = Math.abs(event.touches[0].clientY - dragging.y0);
        if (down > side) dragging.sw.disabled = true;
        if (Math.max(side, down) > 6) dragging.scroll = false;
      }
      // 還沒要震之前不動它，一般點按照舊。
      if (dragging.wanted && !dragging.wide) { dragging.wide = true; follow(); }
      if (dragging.wanted) { dragging.wanted = false; dragging.side = 1 - dragging.side; }
      if (dragging.wide) follow();
    }, quiet);
    ['touchend', 'touchcancel'].forEach(function (name) {
      window.addEventListener(name, function (event) {
        if (!dragging || event.composedPath()[0] !== dragging.from) return;
        var done = dragging;
        dragging = null;
        if (surfaces.has(done.from)) done.sw.disabled = false;
        if (!done.wide) return;
        // 先藏起來：放手那一下不要再震，也不要變成點擊。
        done.sw.style.setProperty('display', 'none', 'important');
        void done.box.offsetWidth;
        setTimeout(function () { done.sw.style.cssText = done.old; }, 80);
      }, quiet);
    });
  }
  window.StockBotHaptics.tick = tick;
  window.StockBotHaptics.dragSurface = dragSurface;

  function cover(el) {
    if (el.__hxCover || el.closest('.hx-cover') || skipped(el) || tooBig(el)) return;
    if (window.getComputedStyle(el).position === 'static') {
      el.classList.add('hx-host');
      // 有些頁面樣式用 !important 把按鈕固定成 static，class 蓋不過；直接寫在元素上。
      el.style.setProperty('position', 'relative', 'important');
      el.__hxPositioned = true;
    }
    var sw = document.createElement('input');
    sw.type = 'checkbox';
    sw.setAttribute('switch', '');
    sw.className = 'hx-cover';
    // 寫在元素自己的 style 上：頁面樣式（例如選股頁已選分頁的 `button.on *{opacity:1!important}`）蓋不過它。
    sw.style.setProperty('opacity', '0.02', 'important');
    sw.tabIndex = -1;
    sw.setAttribute('aria-hidden', 'true');
    // 手指落在開關上再滑動時，iPhone 會把開關「拖」過去，也算一次點擊。
    // 只有手指幾乎沒動、很快放開的才算真的點按，其餘當成捲動，不轉給按鈕。
    var touch = null, inNav = !!el.closest('.app-bottom-nav');
    sw.addEventListener('touchstart', function (event) {
      var t = event.touches[0];
      touch = { x: t.clientX, y: t.clientY, at: Date.now(), moved: false };
    }, { passive: true });
    sw.addEventListener('touchmove', function (event) {
      var t = event.touches[0];
      if (!touch) return;
      var side = Math.abs(t.clientX - touch.x), down = Math.abs(t.clientY - touch.y), far = Math.max(side, down);
      if (far > 10) touch.moved = true;
      // 手指一滑就把開關停用，iPhone 才會讓頁面照常捲動。按著超過 0.18 秒後系統開始抓開關，
      // 所以那之後只要動一點點就放掉。底部選單的左右滑要靠開關震動，只有往上下滑才放。
      if (!sw.disabled && (inNav ? down > 3 && down > side : far > (Date.now() - touch.at > 180 ? 0 : 3))) sw.disabled = true;
    }, { passive: true });
    function letScroll(event) {
      if (!sw.disabled) return;
      var gesture = touch;
      touch = null;
      setTimeout(function () { sw.disabled = false; sw.checked = false; }, 350);
      // 只是點的時候手抖了一下：開關已停用，直接替按鈕補一次點擊。
      if (event.type === 'touchend' && gesture && !gesture.moved && Date.now() - gesture.at <= 600 &&
          !el.disabled && el.getAttribute('aria-disabled') !== 'true') setTimeout(function () {
        // 不用 el.click()：持股的排序鈕會在處理途中再點自己一次，那樣會被瀏覽器略過。
        if (el.isConnected) el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
      }, 0);
    }
    sw.addEventListener('touchend', letScroll, { passive: true });
    sw.addEventListener('touchcancel', letScroll, { passive: true });
    // 上面已經補過的那一下，手機若又自己送一次點擊就不算，免得按一次變兩次。
    el.addEventListener('click', function (event) {
      if (sw.disabled && event.isTrusted) { event.preventDefault(); event.stopImmediatePropagation(); }
    }, true);
    sw.addEventListener('click', function (event) {
      // 開關本身吃掉這次點擊（手機會震），再把點擊轉給底下的按鈕。
      event.stopPropagation();
      // 開關每次都退回「關」：亮起的綠色開關即使只有 2% 透明度，在白底按鈕上也會浮出一塊淡色方框。
      sw.checked = false;
      var gesture = touch;
      touch = null;
      if (gesture && (gesture.moved || Date.now() - gesture.at > 600)) return;
      if (el.disabled || el.getAttribute('aria-disabled') === 'true') return;
      // 站內換頁可能在這一瞬間就把按鈕換掉（已看過的頁面直接從快取顯示）。
      // 這時按鈕已不在頁面上，再對它 click 會被當成一般連結，整頁重新載入。
      setTimeout(function () { if (el.isConnected) el.click(); }, 0);
    });
    el.__hxCover = sw;
    el.appendChild(sw);
    // 保險：開關一定要跟按鈕一樣大。若還是撐到整個畫面（會擋住捲動、到處都震），就拿掉。
    var a = sw.getBoundingClientRect(), b = el.getBoundingClientRect();
    if (a.width > b.width + 4 || a.height > b.height + 4) uncover(sw);
  }

  function uncover(sw) {
    var el = sw.parentNode;
    sw.remove();
    if (el) {
      el.__hxCover = null;
      el.classList.remove('hx-host');
      if (el.__hxPositioned) { el.style.removeProperty('position'); el.__hxPositioned = false; }
    }
  }

  // 排行榜一頁就有上千個展開鈕：只在按鈕捲到畫面附近（或展開後看得到）時才蓋開關。
  var watched = new WeakSet();
  var nearby = window.IntersectionObserver ? new IntersectionObserver(function (entries) {
    var selector = targets(mode());
    entries.forEach(function (entry) {
      if (!entry.isIntersecting) return;
      nearby.unobserve(entry.target);
      watched.delete(entry.target);
      if (entry.target.isConnected && entry.target.matches(selector)) cover(entry.target);
    });
  }, { rootMargin: '300px 0px' }) : null;

  function scanIOS() {
    var current = mode(), selector = targets(current);
    // 換成較少震動的模式時，拿掉不再需要的開關。
    Array.prototype.forEach.call(document.querySelectorAll('input.hx-cover'), function (sw) {
      if (!sw.parentNode || !sw.parentNode.matches(selector) || skipped(sw.parentNode) || tooBig(sw.parentNode)) uncover(sw);
    });
    Array.prototype.forEach.call(document.querySelectorAll(selector), function (el) {
      if (el.__hxCover || watched.has(el) || el.closest('.hx-cover')) return;
      if (!nearby) { cover(el); return; }
      watched.add(el);
      nearby.observe(el);
    });
    // 通知卡片的開關本來就是 checkbox：變成原生開關（會震），關閉模式就還原。
    Array.prototype.forEach.call(document.querySelectorAll('.push-switch-input'), function (input) {
      if (current === 'off') { input.removeAttribute('switch'); input.classList.remove('hx-native'); }
      else if (!input.hasAttribute('switch')) { input.setAttribute('switch', ''); input.classList.add('hx-native'); }
    });
  }

  var pending = false;
  function rescan() {
    if (pending) return;
    pending = true;
    (window.requestAnimationFrame || setTimeout)(function () {
      pending = false;
      ensureCard();
      if (isIOS) scanIOS();
    });
  }

  function start() {
    rescan();
    // 頁面切換是原地換內容（不整頁重載），新出現的按鈕也要蓋上開關。
    new MutationObserver(rescan).observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
