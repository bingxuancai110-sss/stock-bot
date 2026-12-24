/* Small moments of motion that tell you something happened.
 *
 * - 持股配置 donut: the first time it scrolls into view, the slices draw in
 *   one after another around the ring. Later updates keep the existing
 *   slice-to-slice animation in position-allocation.js.
 * - Bell badge: when the unread count appears or goes up, the badge pops
 *   and the bell gives a short ring.
 * - 今日 market status: while quotes are live (盤中…), the status dot pulses.
 *
 * Everything uses the Web Animations API on content that is already visible:
 * if this script fails, nothing is hidden. prefers-reduced-motion turns it
 * all off.
 */
(function () {
  'use strict';
  if (window.StockBotMotionPolish) return;
  var reduced = window.matchMedia ? matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  function still() { return reduced.matches || document.hidden || !Element.prototype.animate; }

  /* ---- 持股配置 donut ---------------------------------------------------- */
  var revealed = new WeakSet();
  var watching = new WeakSet();
  var DRAW_MS = 620;
  var seen = window.IntersectionObserver ? new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (entry.isIntersecting && entry.intersectionRatio >= 0.35) {
        seen.unobserve(entry.target);
        drawDonut(entry.target);
      }
    });
  }, { threshold: [0, 0.35, 0.6] }) : null;

  function drawDonut(box) {
    if (revealed.has(box) || !box.isConnected) return;
    revealed.add(box);
    if (still()) return;
    var slices = Array.prototype.slice.call(box.querySelectorAll('circle.allocation-slice'));
    var circumference = 2 * Math.PI * 40;
    slices.forEach(function (slice) {
      var dash = String(slice.getAttribute('stroke-dasharray') || '').split(/[ ,]+/).map(Number);
      var arc = dash[0], start = -Number(slice.getAttribute('stroke-dashoffset') || 0);
      if (!(arc > 0) || !(start >= 0)) return;
      // Draw clockwise as one stroke: each slice starts where the last ended.
      slice.animate([
        { strokeDasharray: '0 ' + circumference },
        { strokeDasharray: arc + ' ' + circumference }
      ], {
        duration: Math.max(90, DRAW_MS * arc / circumference),
        delay: DRAW_MS * start / circumference,
        easing: 'linear', fill: 'backwards'
      });
    });
    var center = box.querySelector('[data-allocation-center-weight]');
    if (center) {
      center.animate([{ opacity: 0, scale: '.92' }, { opacity: 1, scale: '1' }],
                     { duration: 280, delay: DRAW_MS * 0.55, easing: 'cubic-bezier(.22,.8,.26,1)', fill: 'backwards' });
    }
  }

  function watchDonuts(scope) {
    if (!seen) return;
    (scope || document).querySelectorAll('.position-allocation[data-allocation-ready="true"]').forEach(function (box) {
      if (revealed.has(box) || watching.has(box)) return;
      watching.add(box);
      seen.observe(box);
    });
  }

  /* ---- Bell badge -------------------------------------------------------- */
  var BELL_KEY = 'stockbot-bell-count';
  var bellCount = null;
  function storedCount() {
    try { return Number(sessionStorage.getItem(BELL_KEY) || 0); } catch (ignore) { return 0; }
  }
  function storeCount(count) {
    try { sessionStorage.setItem(BELL_KEY, String(count)); } catch (ignore) {}
  }
  function readBell() {
    var dot = document.querySelector('.app-notice-link .app-notice-dot');
    if (!dot) return;
    var count = dot.hidden ? 0 : Number(dot.dataset.noticeCount || dot.textContent || 0) || 0;
    var before = bellCount === null ? storedCount() : bellCount;
    bellCount = count;
    storeCount(count);
    if (count > before && !still()) ringBell(dot);
  }
  function ringBell(dot) {
    dot.animate([
      { scale: '.3', opacity: 0 },
      { scale: '1.22', opacity: 1, offset: 0.55 },
      { scale: '.94', offset: 0.8 },
      { scale: '1', opacity: 1 }
    ], { duration: 420, easing: 'cubic-bezier(.22,.8,.26,1)' });
    var icon = dot.parentElement && dot.parentElement.querySelector('svg');
    if (icon) {
      icon.animate([
        { rotate: '0deg' }, { rotate: '14deg', offset: 0.18 }, { rotate: '-11deg', offset: 0.4 },
        { rotate: '7deg', offset: 0.6 }, { rotate: '-3deg', offset: 0.8 }, { rotate: '0deg' }
      ], { duration: 620, easing: 'cubic-bezier(.22,.8,.26,1)', delay: 80 });
    }
  }

  /* ---- 今日 market status dot ------------------------------------------- */
  function markLive() {
    document.querySelectorAll('#hv2 .home-market-details').forEach(function (details) {
      var label = details.querySelector('.home-market-status');
      var live = !!label && /^盤中/.test(label.textContent.trim()) && !details.classList.contains('is-pending');
      if (details.classList.contains('is-live') !== live) details.classList.toggle('is-live', live);
    });
  }

  /* ---- Wiring ------------------------------------------------------------ */
  var frame = 0;
  function scan() {
    frame = 0;
    watchDonuts(document);
    readBell();
    markLive();
  }
  function schedule() { if (!frame) frame = requestAnimationFrame(scan); }

  var observer = new MutationObserver(function (records) {
    for (var i = 0; i < records.length; i++) {
      var record = records[i], target = record.target;
      var element = target.nodeType === 1 ? target : target.parentElement;
      if (!element) continue;
      if (record.type === 'attributes' ||
          element.closest('.app-notice-link, .home-market-details, .position-allocation') ||
          record.addedNodes.length) { schedule(); return; }
    }
  });
  function start() {
    observer.observe(document.body, {
      subtree: true, childList: true, characterData: true,
      attributes: true, attributeFilter: ['data-allocation-ready', 'data-notice-count', 'hidden', 'class']
    });
    scan();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
  document.addEventListener('stockbot:pagecontentready', schedule);

  window.StockBotMotionPolish = { scan: scan, ringBell: function () {
    var dot = document.querySelector('.app-notice-link .app-notice-dot'); if (dot) ringBell(dot);
  } };
})();
