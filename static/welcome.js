/* 歡迎頁／介紹頁互動：手機截圖輪播（點底欄切頁、手一碰就停）＋註冊／登入切換 */
(function () {
  'use strict';
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

  // 圖片比畫面高很多時，換到這頁就慢慢往下捲，像真的在滑
  function setPan(img, view, extra) {
    if (!img || !view) return 0;
    var d = img.getBoundingClientRect().height - view.getBoundingClientRect().height + (extra || 0);
    var pan = d > 120 ? -Math.min(d, 520) : 0;
    var box = img.parentNode;
    box.style.setProperty('--pan', pan + 'px');
    box.classList.toggle('pan', pan < 0);
    return pan;
  }

  document.querySelectorAll('[data-wl-phone]').forEach(function (box) {
    var slides = [].slice.call(box.querySelectorAll('.wl-slide'));
    var btns = [].slice.call(box.querySelectorAll('.wl-pnav button'));
    var caps = [].slice.call(box.querySelectorAll('.wl-cap'));
    var prog = [].slice.call(box.querySelectorAll('.wl-prog i'));
    var cur = -1, timer = 0, auto = !reduce, DWELL = 4300;
    box.style.setProperty('--wl-dur', DWELL / 1000 + 's');
    function show(i, manual) {
      var prev = cur; cur = i;
      box.style.setProperty('--ti', i);
      slides.forEach(function (e, k) {
        e.classList.toggle('on', k === i);
        e.classList.toggle('out', k === prev && k !== i);
        if (k === i) {
          var sh = e.querySelector('.wl-shotimg');
          if (sh) { sh.classList.remove('pan'); void sh.offsetWidth; if (!reduce) setPan(sh.querySelector('img'), e); }
        }
      });
      btns.forEach(function (e, k) { e.classList.toggle('on', k === i); });
      caps.forEach(function (e, k) { e.classList.toggle('on', k === i); });
      prog.forEach(function (e, k) { e.className = k < i ? 'done' : (k === i ? 'on' : ''); });
      clearTimeout(timer);
      if (manual) { auto = false; box.classList.add('is-touched'); return; }
      if (auto) timer = setTimeout(function () {
        var nx = (i + 1) % slides.length;
        box.style.setProperty('--fi', nx); box.classList.add('is-tapping'); // 手指先移到下一個分頁再點
        timer = setTimeout(function () { box.classList.remove('is-tapping'); show(nx); }, 520);
      }, DWELL - 520);
    }
    btns.forEach(function (b, i) { b.addEventListener('click', function () { show(i, true); }); });
    box.style.setProperty('--fi', 0);
    var first = slides[0] && slides[0].querySelector('img');
    if (first && !first.complete) first.addEventListener('load', function () { if (cur === 0) show(0); }, { once: true });
    show(0);
  });

  // 「內頁長這樣」：手機上像翻牌一樣，中間那張放大、兩旁縮小變淡；停在哪張就自動往下捲那頁
  document.querySelectorAll('.wl-screens2').forEach(function (row) {
    var cards = [].slice.call(row.querySelectorAll('.wl-shot2'));
    if (!cards.length) return;
    var dots = document.createElement('div'); dots.className = 'wl-dots'; dots.setAttribute('aria-hidden', 'true');
    cards.forEach(function () { dots.appendChild(document.createElement('i')); });
    row.parentNode.insertBefore(dots, row.nextSibling);
    var dotEls = [].slice.call(dots.children), active = -1, raf = 0, touched = false, autoT = 0, inView = false;
    function measure() {
      var rr = row.getBoundingClientRect(), mid = rr.left + rr.width / 2, best = 0, bd = 1e9;
      var flex = getComputedStyle(row).display === 'flex';
      cards.forEach(function (c, k) {
        var r = c.getBoundingClientRect(), cm = r.left + r.width / 2, d = Math.abs(cm - mid);
        if (d < bd) { bd = d; best = k; }
        if (flex && !reduce) {
          var t = Math.min(1, d / (r.width || 1));
          c.style.transform = 'scale(' + (1 - t * 0.08).toFixed(3) + ')';
          c.style.opacity = (1 - t * 0.45).toFixed(3);
        } else { c.style.transform = ''; c.style.opacity = ''; }
      });
      if (best !== active) {
        active = best;
        dotEls.forEach(function (d, k) { d.classList.toggle('on', k === best); });
        cards.forEach(function (c, k) {
          var sh = c.querySelector('.wl-shotimg');
          c.classList.toggle('is-active', k === best);
          if (sh) { sh.classList.remove('pan'); if (k === best && flex && !reduce) { void sh.offsetWidth; setPan(sh.querySelector('img'), c.querySelector('.wl-shot2-view')); } }
        });
      }
    }
    function onScroll() { cancelAnimationFrame(raf); raf = requestAnimationFrame(measure); }
    row.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    ['touchstart', 'pointerdown', 'wheel'].forEach(function (ev) { row.addEventListener(ev, function () { touched = true; clearInterval(autoT); }, { passive: true }); });
    function next() {
      if (touched || !inView || getComputedStyle(row).display !== 'flex') return;
      var k = (active + 1) % cards.length, c = cards[k];
      row.scrollTo({ left: c.offsetLeft - (row.clientWidth - c.offsetWidth) / 2, behavior: 'smooth' });
    }
    if ('IntersectionObserver' in window && !reduce) {
      new IntersectionObserver(function (es) { inView = es[0].isIntersecting; }, { threshold: 0.5 }).observe(row);
      autoT = setInterval(next, 3800);
    }
    // 電腦版：滑鼠移上去，截圖慢慢往下捲
    cards.forEach(function (c) {
      c.addEventListener('mouseenter', function () {
        if (getComputedStyle(row).display === 'flex') return;
        var sh = c.querySelector('.wl-shotimg'); if (!sh) return;
        setPan(sh.querySelector('img'), c.querySelector('.wl-shot2-view')); sh.classList.add('hover-pan');
      });
      c.addEventListener('mouseleave', function () { var sh = c.querySelector('.wl-shotimg'); if (sh) sh.classList.remove('hover-pan', 'pan'); });
    });
    window.addEventListener('load', measure); measure();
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
      '<div class="wl-sheet-body"><div class="wl-sheet-phone"><img src="/static/about/' + key + '.jpg?v=2" alt="' + title + '頁面畫面"></div>' +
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
  // 往下滑時，每個區塊的卡片依序淡入（減少動態效果時不做；介紹頁另有自己的一套）
  (function () {
    if (!('IntersectionObserver' in window) || document.body.classList.contains('wl-ab')) return;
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
    var end = document.querySelector('.wl-closing, .ab-closing');
    function upd() {
      var past = hero.getBoundingClientRect().bottom < 0;
      var atEnd = end && end.getBoundingClientRect().top < window.innerHeight;
      var st = document.querySelector('[data-ab-story]'), inStory = false;
      if (st) { var sr = st.getBoundingClientRect(); inStory = sr.top < window.innerHeight * 0.5 && sr.bottom > window.innerHeight * 0.5; }
      bar.classList.toggle('is-on', past && !atEnd && !inStory);
    }
    window.addEventListener('scroll', upd, { passive: true }); upd();
  })();
  // ───── 介紹頁：往下滑才出現（從下、左、右滑進或放大），首屏開場、逐頁導覽 ─────
  (function () {
    var body = document.body;
    if (!body.classList.contains('wl-ab')) return;
    var reduce2 = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

    // 逐頁導覽：手機固定在畫面上，往下滑換頁
    var story = document.querySelector('[data-ab-story]');
    if (story) {
      var slides = [].slice.call(story.querySelectorAll('.ab-slide'));
      var panes = [].slice.call(story.querySelectorAll('.ab-pane'));
      var tabs = [].slice.call(story.querySelectorAll('[data-ab-go]'));
      var navs = [].slice.call(story.querySelectorAll('.ab-dnav span'));
      var n = slides.length, cur = 0, raf = 0;
      if (navs[0]) navs[0].classList.add('on');
      var set = function (i) {
        if (i === cur) return;
        var back = i < cur; cur = i;
        story.style.setProperty('--ai', i);
        story.classList.toggle('is-back', back);
        slides.forEach(function (e, k) { e.classList.toggle('out', e.classList.contains('on') && k !== i); e.classList.toggle('on', k === i); });
        panes.forEach(function (e, k) { e.classList.toggle('out', e.classList.contains('on') && k !== i); e.classList.toggle('on', k === i); });
        tabs.forEach(function (e, k) { e.classList.toggle('on', k === i); e.classList.toggle('done', k < i); });
        navs.forEach(function (e, k) { e.classList.toggle('on', k === i); });
      };
      var calc = function () {
        var r = story.getBoundingClientRect(), span = r.height - window.innerHeight;
        var p = span > 0 ? Math.min(0.999, Math.max(0, -r.top / span)) : 0;
        story.style.setProperty('--ap', p.toFixed(4));
        set(Math.floor(p * n));
      };
      window.addEventListener('scroll', function () { cancelAnimationFrame(raf); raf = requestAnimationFrame(calc); }, { passive: true });
      window.addEventListener('resize', calc);
      tabs.forEach(function (b, i) {
        b.addEventListener('click', function () {
          var top = story.getBoundingClientRect().top + window.scrollY, span = story.offsetHeight - window.innerHeight;
          window.scrollTo({ top: top + span * (i + 0.5) / n, behavior: reduce2 ? 'auto' : 'smooth' });
        });
      });
      calc();
    }

    if (reduce2 || !('IntersectionObserver' in window)) { body.classList.add('ab-ready'); return; }

    // 標記要「滑到才出現」的東西：方向、延遲
    var plan = [
      ['.ab-intro h2', 'up', 0], ['.ab-intro p', 'up', 1],
      ['.ab-stage', 'zoom', 0],
      ['.wl-notes-copy', 'left', 0], ['.wl-lock-scr', 'right', 1], ['.wl-note', 'drop', 'i'], ['.wl-demo-note2', 'up', 3],
      ['.ab-head', 'up', 0], ['.wl-theme', 'rise', 'i'], ['.wl-step', 'up', 'i'],
      ['.wl-faq details', 'left', 'i'], ['.ab-closing', 'zoom', 0], ['.wl-foot', 'up', 0]
    ];
    var els = [];
    plan.forEach(function (row) {
      document.querySelectorAll(row[0]).forEach(function (el, idx) {
        if (el.hasAttribute('data-rv')) return;
        var d = row[2] === 'i' ? idx : row[2];
        el.setAttribute('data-rv', row[1]);
        el.style.setProperty('--rd', (d * 0.12).toFixed(2) + 's');
        els.push(el);
      });
    });
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
    }, { rootMargin: '0px 0px -12% 0px', threshold: 0.05 });
    els.forEach(function (el) { io.observe(el); });
    // 保險：滑到最底就全部顯示
    window.addEventListener('scroll', function () {
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 30) els.forEach(function (el) { el.classList.add('in'); });
    }, { passive: true });

    // 首屏：文字依序進場、手機從下方升上來；往下滑時手機快一點點往上，帶出前後層次
    requestAnimationFrame(function () { body.classList.add('ab-ready'); setTimeout(function () { body.classList.add('ab-settled'); }, 1800); });
    var phone = document.querySelector('.ab-hero-phone'), hraf = 0;
    window.addEventListener('scroll', function () {
      cancelAnimationFrame(hraf);
      hraf = requestAnimationFrame(function () {
        if (phone && window.scrollY < 1400) phone.style.setProperty('--py', (window.scrollY * -0.03).toFixed(1) + 'px');
      });
    }, { passive: true });
  })();
})();
