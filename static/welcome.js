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

  document.querySelectorAll('[data-wl-feature]').forEach(function (f) {
    function tog() { var o = f.classList.toggle('is-open'); f.setAttribute('aria-expanded', o ? 'true' : 'false'); }
    f.addEventListener('click', tog);
    f.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); tog(); } });
  });
})();
