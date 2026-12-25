/* Pull to refresh for the home-screen app.
 *
 * Safari has its own pull-to-refresh, but an app opened from the iPhone home
 * screen has none, so the only way to fetch fresh numbers was to switch tabs.
 * Pull down at the top of a page and let go to reload just the page content
 * (window.StockBotRefreshPage); the header, bottom bar and scroll stay put.
 *
 * Listeners are passive: scrolling is never blocked or delayed. The gesture
 * is ignored inside text fields, sheets, inner scroll areas and charts that
 * use the finger themselves.
 */
(function () {
  'use strict';
  if (window.StockBotPullRefresh) return;

  var READY = 64;          // indicator travel needed to refresh
  var MAX = 104;           // furthest the indicator follows the finger
  var RESIST = 0.5;        // finger distance -> indicator distance
  var reduced = window.matchMedia ? matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };

  function standalone() {
    return (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || navigator.standalone === true;
  }

  var enabled = standalone();
  var node = null, label = null, status = null;
  var gesture = null;      // {x, y, pull, decided}
  var state = 'idle';      // idle | pulling | refreshing | done
  var finishTimer = 0, hideTimer = 0;

  function build() {
    if (node) return;
    node = document.createElement('div');
    node.className = 'sb-ptr';
    node.setAttribute('aria-hidden', 'true');
    node.innerHTML =
      '<span class="sb-ptr-dial"><svg viewBox="0 0 24 24" focusable="false">' +
      '<circle class="sb-ptr-track" cx="12" cy="12" r="9"/>' +
      '<circle class="sb-ptr-ring" cx="12" cy="12" r="9" pathLength="100"/>' +
      '<path class="sb-ptr-arrow" d="M12 7.5v8.5M8.2 12.4 12 16.2l3.8-3.8"/>' +
      '<path class="sb-ptr-check" d="M7.6 12.4l3 3 5.8-6.2" pathLength="10"/>' +
      '</svg></span><span class="sb-ptr-label"></span>';
    label = node.querySelector('.sb-ptr-label');
    status = document.createElement('div');
    status.className = 'sb-ptr-status';
    status.setAttribute('role', 'status');
    document.body.appendChild(node);
    document.body.appendChild(status);
  }

  function headerBottom() {
    var header = document.querySelector('.app-header');
    var rect = header && header.getBoundingClientRect();
    return rect && rect.height ? Math.max(0, rect.bottom) : 0;
  }

  function place(pull) {
    node.style.setProperty('--sb-ptr-y', Math.round(pull - 52) + 'px');
    node.style.setProperty('--sb-ptr-progress', Math.min(100, Math.round(pull / READY * 100)));
    node.style.setProperty('--sb-ptr-fade', Math.min(1, pull / 28).toFixed(2));
    // 整頁跟著手指下來 (motion-hand.js)。
    if (window.StockBotHand) window.StockBotHand.pull(Math.round(pull), state !== 'pulling' || !gesture);
  }

  function setLabel(text) { if (label && label.textContent !== text) label.textContent = text; }

  function busy() {
    var content = document.getElementById('app-page-content');
    return !content || content.getAttribute('aria-busy') === 'true';
  }

  function atTop() {
    var root = document.scrollingElement || document.documentElement;
    return (window.scrollY || root.scrollTop || 0) <= 0;
  }

  function blockedBy(target) {
    if (!target || !target.closest) return true;
    if (target.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"], dialog[open], ' +
                       '.sb-ptr, .lb-sheet[open], .ui-chart-readout, [data-no-pull-refresh]')) return true;
    if (document.querySelector('dialog[open]')) return true;
    // An inner area that is itself scrolled down should scroll, not refresh.
    for (var el = target; el && el !== document.body; el = el.parentElement) {
      if (el.scrollTop > 0) {
        var overflow = getComputedStyle(el).overflowY;
        if (overflow === 'auto' || overflow === 'scroll') return true;
      }
    }
    return false;
  }

  function settle(done) {
    node.classList.add('is-settling');
    clearTimeout(hideTimer);
    hideTimer = setTimeout(function () {
      node.classList.remove('is-settling');
      if (done) done();
    }, reduced.matches ? 160 : 280);
  }

  function reset() {
    state = 'idle';
    gesture = null;
    if (!node) return;
    node.classList.remove('is-active', 'is-ready', 'is-refreshing', 'is-done', 'is-failed');
    place(0);
  }

  function retract() {
    if (!node) { reset(); return; }
    place(0);
    node.style.setProperty('--sb-ptr-fade', '0');
    settle(reset);
  }

  function finish(ok) {
    if (state !== 'refreshing') return;
    clearTimeout(finishTimer);
    document.removeEventListener('stockbot:routecomplete', onRouteComplete);
    document.removeEventListener('stockbot:pagecontentready', onContentReady);
    state = 'done';
    var failed = ok === false;
    node.classList.remove('is-refreshing');
    node.classList.add(failed ? 'is-failed' : 'is-done');
    setLabel(failed ? '更新失敗，保留原畫面' : '已更新');
    buzz(failed ? 30 : [8, 60, 8]);
    status.textContent = failed ? '更新失敗，保留原畫面' : '頁面已更新';
    if (!failed && window.StockBotHand) window.StockBotHand.refreshed();
    hideTimer = setTimeout(retract, failed ? 1600 : 700);
  }

  // Android only: a short buzz on release and a double tick when it's done.
  // iPhone Safari has no vibration API and a drag never counts as a tap on a
  // native switch (see static/haptics.js), so there the dial's pop is the cue.
  function buzz(pattern) {
    if (typeof navigator.vibrate !== 'function') return;
    if (window.StockBotHaptics && window.StockBotHaptics.mode() === 'off') return;
    try { navigator.vibrate(pattern); } catch (ignore) {}
  }

  function onRouteComplete(event) { finish(event && event.detail ? event.detail.ok : undefined); }
  function onContentReady() { finish(true); }

  function refresh() {
    state = 'refreshing';
    node.classList.remove('is-ready');
    node.classList.add('is-refreshing');
    setLabel('更新中…');
    status.textContent = '正在更新頁面';
    place(READY);
    settle();
    document.addEventListener('stockbot:routecomplete', onRouteComplete);
    document.addEventListener('stockbot:pagecontentready', onContentReady);
    // Never leave the indicator spinning if the page never reports back.
    finishTimer = setTimeout(function () { finish(undefined); }, 20000);
    if (typeof window.StockBotRefreshPage === 'function') {
      window.StockBotRefreshPage();
    } else {
      window.location.reload();
    }
  }

  function begin(event) {
    if (!enabled || state !== 'idle' || event.touches.length !== 1 || !atTop() || busy() ||
        blockedBy(event.target)) { gesture = null; return; }
    var touch = event.touches[0];
    gesture = { x: touch.clientX, y: touch.clientY, pull: 0, decided: false };
  }

  function move(event) {
    if (!gesture || state === 'refreshing' || state === 'done') return;
    if (event.touches.length !== 1 || event.defaultPrevented) { cancel(); return; }
    var touch = event.touches[0];
    var dx = touch.clientX - gesture.x, dy = touch.clientY - gesture.y;
    if (!gesture.decided) {
      if (Math.abs(dx) < 6 && Math.abs(dy) < 6) return;
      // Only a downward, mostly vertical drag that starts at the very top.
      if (dy <= 0 || Math.abs(dx) > dy || !atTop()) { cancel(); return; }
      gesture.decided = true;
      build();
      node.style.setProperty('--sb-ptr-top', headerBottom() + 'px');
      node.classList.remove('is-settling', 'is-done', 'is-failed');
      node.classList.add('is-active');
      state = 'pulling';
    }
    if (window.scrollY > 0 && gesture.pull === 0) { cancel(); return; }
    var pull = Math.max(0, Math.min(MAX, dy * RESIST));
    gesture.pull = pull;
    place(pull);
    var ready = pull >= READY;
    node.classList.toggle('is-ready', ready);
    setLabel(ready ? '放開即可更新' : '下拉更新');
  }

  function end() {
    if (!gesture) return;
    var pull = gesture.pull;
    gesture = null;
    if (state !== 'pulling') return;
    if (pull >= READY && !busy()) { buzz(12); refresh(); }
    else retract();
  }

  function cancel() {
    var wasPulling = state === 'pulling';
    gesture = null;
    if (wasPulling) retract();
  }

  window.addEventListener('touchstart', begin, { passive: true });
  window.addEventListener('touchmove', move, { passive: true });
  window.addEventListener('touchend', end, { passive: true });
  window.addEventListener('touchcancel', cancel, { passive: true });
  window.addEventListener('pagehide', function () { clearTimeout(finishTimer); clearTimeout(hideTimer); reset(); });

  window.StockBotPullRefresh = {
    enabled: function () { return enabled; },
    // For testing outside the home-screen app; not used by the page itself.
    enable: function () { enabled = true; },
    disable: function () { enabled = false; cancel(); }
  };
})();
