/* 今日頁「大盤多空」與籌碼專區。進場動畫（指針、長條、數字）每次進首頁、卡片捲進畫面時播一次。 */
(function () {
  'use strict';
  if (window.StockBotMarketPulse) return;
  var cache = {};
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function today() {
    var d = new Date();
    return d.getFullYear() + '-' + (d.getMonth() + 1) + '-' + d.getDate();
  }
  // 開場畫面還蓋著頁面時先等它退場，不然動畫在後面播完你就看不到。
  function loaderGone() {
    var l = document.getElementById('loading');
    return !l || l.classList.contains('is-hidden') || l.classList.contains('is-complete') || getComputedStyle(l).display === 'none';
  }
  function whenReady(fn) {
    var n = 0;
    (function tick() { if (loaderGone() || ++n > 50) fn(); else setTimeout(tick, 100); })();
  }
  function countUp(root) {
    root.querySelectorAll('[data-mp2-count]').forEach(function (el) {
      var to = +el.getAttribute('data-mp2-count') || 0, t0 = performance.now(), dur = 900;
      (function step(t) {
        var p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
        el.textContent = Math.round(to * e).toLocaleString('en-US');
        if (p < 1 && el.isConnected) requestAnimationFrame(step);
      })(t0);
    });
  }
  function play(box, cls, key, counts) {
    if (reduce) return;
    var go = function () { whenReady(function () {
      box.classList.add(cls);
      if (counts) countUp(box);
      setTimeout(function () { box.classList.remove(cls); }, 2500);
    }); };
    // 卡片捲進畫面才播；還沒看到就先不算「今天播過」。
    if (!('IntersectionObserver' in window)) { go(); return; }
    var io = new IntersectionObserver(function (entries) {
      if (entries.some(function (e) { return e.isIntersecting; })) { io.disconnect(); go(); }
    }, { threshold: 0.35 });
    io.observe(box);
  }
  function load(box, target, url, cls, key, counts, emptyHtml) {
    var hit = cache[url];
    var done = function (html) {
      if (!target.isConnected) return;
      // 伺服器說「現在不顯示」（開盤中、收盤資料還沒齊）：整張卡拿掉。
      if (!html || !html.trim()) { if (box.hasAttribute('data-market-pulse')) box.remove(); return; }
      target.innerHTML = html;
      play(box, cls, key, counts);
    };
    if (hit && Date.now() - hit.at < 60000) { done(hit.html); return; }
    fetch(url, { credentials: 'same-origin', headers: { 'Accept': 'text/html' } })
      .then(function (r) { return r.ok ? r.text() : Promise.reject(r.status); })
      .then(function (html) { cache[url] = { at: Date.now(), html: html }; done(html); })
      .catch(function () { if (target.isConnected && emptyHtml) target.innerHTML = emptyHtml; });
  }
  function fill() {
    // 伺服器已把內容嵌進頁面：不再等請求，只播進場動畫。
    var pre = document.querySelector('[data-mp2-inline]:not([data-mp2-played])');
    if (pre) { pre.setAttribute('data-mp2-played', '1'); play(pre, 'mp2-play', 'pulse', true); }
    var preChips = document.querySelector('[data-hc-inline]:not([data-hc-played])');
    if (preChips) { preChips.setAttribute('data-hc-played', '1'); play(preChips, 'hc-play', 'chips', false); }
    var box = document.querySelector('[data-market-pulse]:not([data-mp2-loaded])');
    if (box) {
      var body = box.querySelector('[data-market-pulse-body]');
      if (body) {
        box.setAttribute('data-mp2-loaded', '1');
        load(box, body, '/web/api/market-pulse', 'mp2-play', 'pulse', true,
             '<p class="mp2-empty">公開資料暫時讀不到，稍後再試。</p>');
      }
    }
    var chips = document.querySelector('[data-home-chips]:not([data-hc-loaded])');
    if (chips) {
      chips.setAttribute('data-hc-loaded', '1');
      load(chips, chips, '/web/api/home-chips', 'hc-play', 'chips', false, '');
    }
  }
  // 休市日首頁右下角的「籌碼」泡泡：每個休市期間第一次進來彈一下，點開過就不再顯示小紅點。
  function fab() {
    var box = document.querySelector('[data-hc-fab]:not([data-hc-fab-ready])');
    if (!box) return;
    box.setAttribute('data-hc-fab-ready', '1');
    var d = new Date();
    if (d.getDay() === 0) d.setDate(d.getDate() - 1);
    var key = d.getFullYear() + '-' + (d.getMonth() + 1) + '-' + d.getDate();
    var seen = '', bounced = '';
    try { seen = localStorage.getItem('sb_hc_fab_seen') || ''; bounced = localStorage.getItem('sb_hc_fab_bounce') || ''; } catch (e) {}
    if (seen === key) box.classList.add('seen');
    if (bounced !== key && !reduce) {
      box.classList.add('bounce');
      try { localStorage.setItem('sb_hc_fab_bounce', key); } catch (e) {}
    }
    var toggle = box.querySelector('#hc-open');
    if (toggle) toggle.addEventListener('change', function () {
      if (!toggle.checked) return;
      box.classList.add('seen');
      try { localStorage.setItem('sb_hc_fab_seen', key); } catch (e) {}
    });
    // 按住面板頂端往下拉就收起來。
    var startY = null;
    box.querySelectorAll('[data-hc-grab]').forEach(function (grab) {
      grab.addEventListener('touchstart', function (e) { startY = e.touches[0].clientY; }, { passive: true });
      grab.addEventListener('touchmove', function (e) {
        if (startY !== null && e.touches[0].clientY - startY > 60 && toggle) { toggle.checked = false; startY = null; }
      }, { passive: true });
      grab.addEventListener('touchend', function () { startY = null; }, { passive: true });
    });
  }
  // 休市日開著沒關、留到隔天的頁面：不是當天的泡泡就收掉。
  function dropOldFab() {
    var box = document.querySelector('[data-hc-fab]');
    var now = new Date(Date.now() + 288e5), day = now.getUTCDay();  // 台灣時間
    if (box && day > 0 && day < 6 && box.dataset.hcFab !== now.toISOString().slice(0, 10)) box.remove();
  }
  // 盤中（週一至週五 9:00–15:30 台北時間）停在首頁時，每 60 秒靜靜換新大盤多空，不重播動畫。
  function inSession() {
    var t = new Date(Date.now() + (new Date().getTimezoneOffset() + 480) * 60000);
    var m = t.getHours() * 60 + t.getMinutes();
    return t.getDay() >= 1 && t.getDay() <= 5 && m >= 540 && m < 930;
  }
  var pulseTimer = null, lastPulseAt = Date.now(), pulseBusy = false;
  function refreshNow() {
    var body = document.querySelector('[data-market-pulse-body]');
    if (!body || pulseBusy || !inSession()) return;
    pulseBusy = true;
    fetch('/web/api/market-pulse', { credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'text/html' } })
      .then(function (r) { return r.ok ? r.text() : Promise.reject(r.status); })
      .then(function (html) {
        lastPulseAt = Date.now();
        if (!body.isConnected) return;
        if (!html || !html.trim()) { var sec = body.closest('[data-market-pulse]'); if (sec) sec.remove(); return; }
        if (html.indexOf('mp2-empty') !== -1) return;
        cache['/web/api/market-pulse'] = { at: Date.now(), html: html };
        body.innerHTML = html;
      }).catch(function () {}).then(function () { pulseBusy = false; });
  }
  function autoRefresh() {
    // 伺服器嵌進頁面的內容可能是幾分鐘前的快取：盤中一進來就先換一次新的。
    var inline = document.querySelector('[data-mp2-inline][data-mp2-at]');
    if (inline && inSession() && Date.now() / 1000 - (+inline.getAttribute('data-mp2-at') || 0) > 60) {
      inline.removeAttribute('data-mp2-at');
      refreshNow();
    }
    if (pulseTimer) return;
    pulseTimer = setInterval(function () {
      var body = document.querySelector('[data-market-pulse-body]');
      if (!body || !body.isConnected) { clearInterval(pulseTimer); pulseTimer = null; return; }
      if (document.hidden) return;
      refreshNow();
    }, 60000);
  }
  // 切回 App／從背景回來時，如果超過一分鐘沒換新就馬上換。
  function onBack() {
    if (!document.hidden) dropOldFab();
    if (!document.hidden && Date.now() - lastPulseAt > 60000) refreshNow();
  }
  document.addEventListener('visibilitychange', onBack);
  window.addEventListener('pageshow', onBack);
  var baseFill = fill;
  fill = function () { baseFill(); dropOldFab(); fab(); autoRefresh(); };
  window.StockBotMarketPulse = { fill: fill };
  document.addEventListener('stockbot:pagecontentready', fill);
  document.addEventListener('stockbot:homedetailready', fill);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fill); else fill();
})();
