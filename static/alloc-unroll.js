/*
 * 持股頁「資產配置」：圓環捲開成長條。
 * 只負責畫圖與動畫；權重、顏色、現金都讀 position-allocation.js 維護的圖例按鈕
 * (data-allocation-weight 與色點)，不自己計算任何數字。
 * 進入畫面時先顯示圓環，接著像捲尺一樣攤平成長條；點圖可以在圓環／長條之間切換。
 * 開場時高度一直是長條的高度，圓環借用下面圖例和現金列的位置（它們等攤平才出現），底下的清單不會上下跳。
 */
(function () {
  'use strict';
  if (window.StockBotAllocUnroll) return;
  var SVGNS = 'http://www.w3.org/2000/svg';
  var reduce = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  var UNROLL_MS = 820, HOLD_MS = 380;

  function ease(t) { return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function clamp(t) { return Math.max(0, Math.min(1, t)); }

  function segments(box) {
    var acc = 0, out = [];
    box.querySelectorAll('.position-allocation-legend [data-allocation-select]').forEach(function (btn) {
      var w = Number(btn.dataset.allocationWeight || 0);
      if (!(w > 0)) return;
      var dot = btn.querySelector('i');
      out.push({ code: btn.dataset.allocationSelect, color: dot ? dot.style.background : '#8b9bab',
                 a: acc / 100, b: (acc + w) / 100, on: btn.getAttribute('aria-pressed') === 'true' });
      acc += w;
    });
    if (acc > 0 && Math.abs(acc - 100) > .01) out.forEach(function (s) { s.a = s.a * 100 / acc; s.b = s.b * 100 / acc; });
    return out;
  }

  // k: 0 = 圓環，1 = 長條。用曲率內插：一條長度 L 的帶子從整圈逐步攤平。
  function draw(state, k, reveal) {
    var stage = state.stage, W = stage.clientWidth || 320, L = W;
    var kk = ease(clamp(k)), segs = segments(state.box);
    var c = (1 - kk) * (2 * Math.PI / L) + 1e-6;
    // 開場只借用圖例和現金列那塊高度：圓環放不下就稍微縮小，攤開途中也多收一點。
    var room = state.intro ? state.room : Infinity;
    var fit = Math.max(.82, Math.min(1, (room - 34) / (L / Math.PI)));
    var sc = lerp(fit, 1, kk) - (state.intro ? .55 : .42) * Math.sin(Math.PI * kk);
    var ax = lerp(W / 2, (W - L * sc) / 2, kk);
    var sw = lerp(20, 12, kk), gap = lerp(1.6, 2, kk), top = lerp(14, 8, kk);
    var ay = top + sw / 2, maxY = ay;
    var anySelected = segs.some(function (s) { return s.on; });
    var used = 0;
    segs.forEach(function (s) {
      var a = s.a * L + gap / 2, b = Math.min(s.b, reveal) * L - gap / 2;
      if (b <= a) return;
      var n = Math.max(4, Math.ceil((b - a) / 3)), d = '';
      for (var i = 0; i <= n; i++) {
        var u = a + (b - a) * i / n;
        var x = ax + Math.sin(c * u) / c * sc, y = ay + (1 - Math.cos(c * u)) / c * sc;
        if (y > maxY) maxY = y;
        d += (i ? 'L' : 'M') + x.toFixed(2) + ' ' + y.toFixed(2);
      }
      // 同一條線改形狀就好。每格刪掉重畫的話，全站監看內容變動的程式都會跟著每格掃一遍整頁。
      var path = state.svg.children[used++];
      if (!path) {
        path = state.svg.appendChild(document.createElementNS(SVGNS, 'path'));
        path.setAttribute('fill', 'none');
      }
      path.setAttribute('d', d);
      path.setAttribute('stroke', s.color);
      path.setAttribute('stroke-width', sw.toFixed(2));
      path.setAttribute('opacity', anySelected && !s.on ? .28 : 1);
    });
    while (state.svg.children.length > used) state.svg.lastElementChild.remove();
    // 攤平後兩端收成圓角；捲動途中不裁，免得切到圓弧。
    state.svg.style.clipPath = kk > .995 ? 'inset(' + (ay - sw / 2) + 'px 0 calc(100% - ' + (ay + sw / 2) + 'px) 0 round 4px)' : '';
    // 圓環時數字在圓心；攤成長條後移到長條下方一行。內容照抄原本圓心的三個欄位
    // (position-allocation 維護)，點圖例時數字變了，ui-feedback 就會播數字滾動。
    var bar = kk >= .5;
    var barBottom = maxY + sw / 2;
    var height = barBottom + lerp(14, 8, kk) + lerp(0, anySelected ? 30 : 0, kk);
    // 28 = 長條上下留白加厚度；下面借來的高度不夠時，差的部分才由這裡撐開。
    if (state.intro) height = Math.max(28, lerp(L / Math.PI * fit + 34 - room + 28, 28, kk));
    stage.style.height = Math.ceil(height) + 'px';
    var centerOpacity = (kk < .5 ? Math.max(0, 1 - kk * 3) : Math.max(0, (kk - .66) * 3)) * clamp(reveal);
    state.center.style.opacity = Math.min(1, centerOpacity);
    state.center.classList.toggle('is-bar', bar);
    state.center.style.top = (bar ? barBottom + 10 : ay + L / (2 * Math.PI) * sc - 27) + 'px';
    // 長條時只有點了某一檔才顯示讀值；總資產上面已經寫了。
    state.center.style.display = centerOpacity <= 0 || (bar && !anySelected) ? 'none' : '';
    syncCenter(state);
    state.k = k;
  }

  function syncCenter(state) {
    var box = state.box;
    [['[data-allocation-center-title]', state.cTitle], ['[data-allocation-center-weight]', state.cWeight],
     ['[data-allocation-center-value]', state.cValue]].forEach(function (pair) {
      var src = box.querySelector(pair[0]), text = src ? src.textContent : '';
      if (pair[1].textContent !== text) pair[1].textContent = text;
      if (src && src.dataset.homeOriginal) pair[1].dataset.homeOriginal = src.dataset.homeOriginal;
    });
  }

  function animate(state, from, to, ms, done) {
    cancelAnimationFrame(state.raf);
    state.busy = true;
    var start = performance.now();
    (function step(now) {
      var p = clamp((now - start) / ms);
      draw(state, lerp(from, to, p), 1);
      if (p < 1) { state.raf = requestAnimationFrame(step); return; }
      state.busy = false;
      if (done) done();
    })(start);
  }

  function legendIn(state) {
    if (reduce.matches) return;
    var cash = state.box.querySelector('.position-cash');
    if (cash && cash.animate) cash.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 420, delay: 140, easing: 'cubic-bezier(.22,.8,.26,1)', fill: 'backwards' });
    state.box.querySelectorAll('.position-allocation-legend .allocation-item').forEach(function (el, i) {
      if (el.animate) el.animate([{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }],
        { duration: 420, delay: i * 40, easing: 'cubic-bezier(.22,.8,.26,1)', fill: 'backwards' });
    });
  }

  function setIntro(state, on) {
    state.intro = on;
    state.box.classList.toggle('alloc-intro', on);
    if (!on) return;
    state.stage.style.height = '28px';
    state.room = state.box.getBoundingClientRect().bottom - state.stage.getBoundingClientRect().top - 10;
  }

  function intro(state) {
    if (state.played) return;
    state.played = true;
    if (reduce.matches) { setIntro(state, false); draw(state, 1, 1); return; }
    state.busy = true;
    var start = performance.now();
    (function grow(now) {
      var p = clamp((now - start) / 520);
      draw(state, 0, 1 - Math.pow(1 - p, 3));
      if (p < 1) { state.raf = requestAnimationFrame(grow); return; }
      state.timer = setTimeout(function () {
        animate(state, 0, 1, UNROLL_MS, function () { setIntro(state, false); legendIn(state); });
      }, HOLD_MS);
    })(start);
  }

  function toggle(state) {
    if (reduce.matches) { draw(state, state.k >= .5 ? 0 : 1, 1); return; }
    clearTimeout(state.timer);
    animate(state, state.k, state.k >= .5 ? 0 : 1, UNROLL_MS * .8);
  }

  function setup(box) {
    if (box.__allocUnroll) return;
    var chart = box.querySelector('.position-allocation-chart');
    var body = box.querySelector('.position-allocation-body');
    if (!chart || !body) return;
    var stage = document.createElement('div');
    stage.className = 'alloc-unroll';
    stage.setAttribute('role', 'button');
    stage.tabIndex = 0;
    stage.setAttribute('aria-label', '切換圓環或長條顯示');
    stage.innerHTML = '<svg aria-hidden="true"></svg><span class="alloc-unroll-center"><small></small><b data-home-sensitive></b><em data-home-sensitive></em></span>';
    chart.insertBefore(stage, body);
    box.classList.add('has-alloc-unroll');
    var state = { box: box, stage: stage, svg: stage.querySelector('svg'),
                  center: stage.querySelector('.alloc-unroll-center'),
                  cTitle: stage.querySelector('.alloc-unroll-center small'),
                  cWeight: stage.querySelector('.alloc-unroll-center b'),
                  cValue: stage.querySelector('.alloc-unroll-center em'), k: 0, played: false,
                  legend: box.querySelector('.position-allocation-legend') };
    box.__allocUnroll = state;
    if (window.IntersectionObserver && !reduce.matches) setIntro(state, true);
    draw(state, 0, 0);
    function activate() { if (!state.played) intro(state); else if (!state.intro) toggle(state); }
    stage.addEventListener('click', activate);
    stage.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activate(); } });
    // 圖例、現金、即時行情改動權重時，用目前的形狀重畫，不重播動畫。
    var legend = box.querySelector('.position-allocation-legend');
    if (legend && window.MutationObserver) {
      new MutationObserver(function () {
        if (!state.busy) draw(state, state.k, state.played ? 1 : 0);
      }).observe(legend, { subtree: true, childList: true, attributes: true,
                           attributeFilter: ['data-allocation-weight', 'aria-pressed', 'style'] });
    }
    var srcCenter = box.querySelector('.position-allocation-center');
    if (srcCenter && window.MutationObserver) {
      new MutationObserver(function () { syncCenter(state); })
        .observe(srcCenter, { subtree: true, childList: true, characterData: true });
    }
    if (window.ResizeObserver) new ResizeObserver(function () { if (state.played) draw(state, state.k, 1); }).observe(stage);
    if (window.IntersectionObserver && !reduce.matches) {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) { if (e.isIntersecting) { io.disconnect(); intro(state); } });
      }, { threshold: .45 });
      io.observe(state.legend || stage);
    } else {
      state.played = true;
      draw(state, 1, 1);
    }
  }

  function scan() {
    document.querySelectorAll('.position-allocation[data-allocation-ready="true"]').forEach(setup);
  }
  window.StockBotAllocUnroll = {
    scan: scan,
    replay: function () {
      var box = document.querySelector('.position-allocation.has-alloc-unroll');
      var st = box && box.__allocUnroll;
      if (!st) return;
      cancelAnimationFrame(st.raf); clearTimeout(st.timer);
      st.played = false; setIntro(st, !reduce.matches); draw(st, 0, 0); intro(st);
    }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', scan); else scan();
  document.addEventListener('stockbot:pagecontentready', scan);
  // 持股頁內容是換頁時才插進來的；現金或行情補齊後才會標成 ready。
  var pending = false;
  if (window.MutationObserver) {
    new MutationObserver(function () {
      if (pending) return;
      pending = true;
      requestAnimationFrame(function () { pending = false; scan(); });
    }).observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-allocation-ready'] });
  }
})();
