/* 歡迎頁／介紹頁互動：手機截圖輪播（點底欄切頁、手一碰就停）＋註冊／登入切換 */
(function () {
  'use strict';
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

  document.querySelectorAll('[data-wl-phone]').forEach(function (box) {
    var slides = [].slice.call(box.querySelectorAll('.wl-slide'));
    var btns = [].slice.call(box.querySelectorAll('.wl-pnav button'));
    var caps = [].slice.call(box.querySelectorAll('.wl-cap'));
    var prog = [].slice.call(box.querySelectorAll('.wl-prog i'));
    var cur = -1, timer = 0, auto = !reduce;
    function show(i, manual) {
      cur = i;
      var scr = box.querySelector('.wl-screen'); if (scr) { scr.scrollLeft = 0; scr.scrollTop = 0; }
      slides.forEach(function (e, k) { e.classList.toggle('on', k === i); });
      btns.forEach(function (e, k) { e.classList.toggle('on', k === i); });
      caps.forEach(function (e, k) { e.classList.toggle('on', k === i); });
      prog.forEach(function (e, k) { e.className = k < i ? 'done' : (k === i ? 'on' : ''); });
      clearTimeout(timer);
      if (manual) { auto = false; box.classList.add('is-touched'); return; }
      if (auto) timer = setTimeout(function () { show((i + 1) % slides.length); }, 3600);
    }
    btns.forEach(function (b, i) { b.addEventListener('click', function () { show(i, true); }); });
    show(0);
  });

  document.querySelectorAll('[data-wl-auth]').forEach(function (card) {
    var seg = card.querySelector('.wl-seg');
    var g = card.querySelector('[data-wl-gbtn]');
    var T = {
      register: ['用 Google 註冊', '10 秒建立你的投資空間', '只會建立新帳號，不會因為 Email 相同就和舊帳號合併。', '/auth/google?mode=register'],
      login: ['用 Google 登入', '回到你原本的持股與設定', '只會開啟既有帳號，你的持股資料都還在。', '/auth/google?mode=login']
    };
    card.querySelectorAll('.wl-seg button').forEach(function (b) {
      b.addEventListener('click', function () {
        var m = b.getAttribute('data-mode'), t = T[m];
        seg.classList.toggle('is-login', m === 'login');
        card.querySelectorAll('.wl-seg button').forEach(function (x) {
          var on = x === b; x.classList.toggle('on', on); x.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        card.querySelector('[data-wl-g1]').textContent = t[0];
        card.querySelector('[data-wl-g2]').textContent = t[1];
        card.querySelector('[data-wl-note]').textContent = t[2];
        g.setAttribute('href', t[3]);
      });
    });
  });

  // 功能卡：點開彈出該頁完整畫面
  var sheet = null, lastFocus = null;
  function closeSheet() {
    if (!sheet) return;
    sheet.classList.remove('is-open'); document.documentElement.classList.remove('wl-sheet-open');
    var s = sheet; sheet = null; setTimeout(function () { s.remove(); }, 260);
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  function openSheet(card) {
    var key = card.getAttribute('data-wl-shot'), title = card.getAttribute('data-wl-title') || '';
    lastFocus = card;
    sheet = document.createElement('div'); sheet.className = 'wl-sheet';
    sheet.innerHTML = '<div class="wl-sheet-card" role="dialog" aria-modal="true" aria-label="' + title + '畫面">' +
      '<div class="wl-sheet-head"><b>' + title + '</b><button type="button" class="wl-sheet-x" aria-label="關閉">×</button></div>' +
      '<div class="wl-sheet-body"><div class="wl-sheet-phone"><img src="/static/about/' + key + '.jpg" alt="' + title + '頁面畫面"></div>' +
      '<p class="wl-sheet-note">畫面為示範資料，登入後看到的是你自己的資料。</p></div>' +
      '<div class="wl-sheet-foot"><a href="/auth/choose">開始使用 →</a></div></div>';
    document.body.appendChild(sheet); document.documentElement.classList.add('wl-sheet-open');
    sheet.addEventListener('click', function (e) { if (e.target === sheet) closeSheet(); });
    sheet.querySelector('.wl-sheet-x').addEventListener('click', closeSheet);
    requestAnimationFrame(function () { sheet && sheet.classList.add('is-open'); });
    sheet.querySelector('.wl-sheet-x').focus();
  }
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeSheet(); });
  document.querySelectorAll('[data-wl-shot]').forEach(function (f) {
    f.addEventListener('click', function () { openSheet(f); });
    f.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openSheet(f); } });
  });
  // 往下滑時，每個區塊的卡片依序淡入（減少動態效果時不做）
  (function () {
    if (!('IntersectionObserver' in window)) return;
    if (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var items = document.querySelectorAll('.wl-section .wl-head, .wl-section [data-wl-shot], .wl-section .wl-step, .wl-section .wl-shot2, .wl-section details, .wl-section .wl-notice, .wl-closing, .wl-stat, .wl-theme, .wl-day-i, .wl-note');
    if (!items.length) return;
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('is-shown'); io.unobserve(e.target); } });
    }, { rootMargin: '0px 0px -4% 0px', threshold: 0 });
    var vh = window.innerHeight || 800;
    items.forEach(function (n) {
      if (n.getBoundingClientRect().top < vh * 0.92) return; // 一進頁就看得到的不藏
      var sib = n.parentNode ? Array.prototype.indexOf.call(n.parentNode.children, n) : 0;
      n.style.transitionDelay = Math.min(sib, 5) * 70 + 'ms';
      n.classList.add('wl-rv');
      io.observe(n);
    });
    // 保險：滑到底或 6 秒後一律顯示，不讓任何內容卡在透明
    function showAll() { document.querySelectorAll('.wl-rv:not(.is-shown)').forEach(function (n) { n.classList.add('is-shown'); }); }
    window.addEventListener('scroll', function () {
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 40) showAll();
    }, { passive: true });
    setTimeout(function () { if (window.scrollY > 0) showAll(); }, 6000);
  })();
  // 數字條：出現時從 0 跳到目標數字
  (function () {
    var nums = document.querySelectorAll('.wl-stat b');
    if (!nums.length || !('IntersectionObserver' in window)) return;
    if (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return; io.unobserve(e.target);
        var t = e.target.firstChild; if (!t || t.nodeType !== 3) return;
        var end = parseInt(t.nodeValue, 10); if (!end) return;
        var t0 = null;
        function tick(ts) { if (!t0) t0 = ts; var k = Math.min(1, (ts - t0) / 900); t.nodeValue = String(Math.round(end * (1 - Math.pow(1 - k, 3)))); if (k < 1) requestAnimationFrame(tick); }
        t.nodeValue = '0'; requestAnimationFrame(tick);
      });
    }, { threshold: 0.4 });
    nums.forEach(function (n) { io.observe(n); });
  })();

  // 手機：滑過首屏後，底部出現「開始使用」；看到最後的收尾區或頁尾就收起來
  (function () {
    var bar = document.querySelector('[data-wl-sticky]');
    var hero = document.querySelector('.wl-hero');
    if (!bar || !hero) return;
    var end = document.querySelector('.wl-closing');
    function upd() {
      var past = hero.getBoundingClientRect().bottom < 0;
      var atEnd = end && end.getBoundingClientRect().top < window.innerHeight;
      bar.classList.toggle('is-on', past && !atEnd);
    }
    window.addEventListener('scroll', upd, { passive: true }); upd();
  })();
})();
