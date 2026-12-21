(function () {
  'use strict';
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  function fab() {
    var box = document.querySelector('[data-mb-fab]:not([data-mb-ready])');
    if (!box) return;
    box.setAttribute('data-mb-ready', '1');
    var d = new Date();
    var key = d.getFullYear() + '-' + (d.getMonth() + 1) + '-' + d.getDate();
    var seen = '', bounced = '';
    try { seen = localStorage.getItem('sb_mb_seen') || ''; bounced = localStorage.getItem('sb_mb_bounce') || ''; } catch (e) {}
    var gone = '';
    try { gone = localStorage.getItem('sb_mb_gone') || ''; } catch (e) {}
    if (gone === key) box.classList.add('gone');
    var toast = box.querySelector('[data-mb-toast]');
    var toastTimer = null;
    function dismiss() {
      var t = box.querySelector('#mb-open'); if (t) t.checked = false;
      box.classList.add('gone');
      try { localStorage.setItem('sb_mb_gone', key); } catch (e) {}
      if (toast) { toast.classList.add('on'); clearTimeout(toastTimer); toastTimer = setTimeout(function () { toast.classList.remove('on'); }, 5000); }
    }
    function undo() {
      box.classList.remove('gone');
      try { localStorage.removeItem('sb_mb_gone'); } catch (e) {}
      if (toast) toast.classList.remove('on');
    }
    box.querySelectorAll('[data-mb-dismiss]').forEach(function (b) {
      b.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); dismiss(); });
    });
    var ub = box.querySelector('[data-mb-undo]'); if (ub) ub.addEventListener('click', undo);
    if (seen === key) box.classList.add('seen');
    if (bounced !== key && !reduce) {
      box.classList.add('bounce');
      try { localStorage.setItem('sb_mb_bounce', key); } catch (e) {}
    }
    var toggle = box.querySelector('#mb-open');
    var body = box.querySelector('[data-mb-body]');
    function load() {
      if (!body || body.getAttribute('data-mb-loaded')) return;
      body.setAttribute('data-mb-loaded', '1');
      fetch('/web/api/morning-brief', { credentials: 'same-origin', headers: { 'Accept': 'text/html' } })
        .then(function (r) { return r.ok ? r.text() : Promise.reject(r.status); })
        .then(function (html) {
          body.innerHTML = html && html.trim() ? html : '<p class="mb-empty">公開資料暫時讀不到，稍後再試。</p>';
          if (!html || !html.trim()) body.removeAttribute('data-mb-loaded');
        })
        .catch(function () {
          body.innerHTML = '<p class="mb-empty">公開資料暫時讀不到，稍後再試。</p>';
          body.removeAttribute('data-mb-loaded');
        });
    }
    // 從早報通知點進來（?open=morning）：直接展開面板，並把網址上的記號拿掉。
    try {
      var url = new URL(location.href);
      if (url.searchParams.get('open') === 'morning' && toggle) {
        url.searchParams.delete('open');
        history.replaceState(history.state, '', url.pathname + (url.search || '') + url.hash);
        setTimeout(function () { toggle.checked = true; toggle.dispatchEvent(new Event('change')); }, 400);
      }
    } catch (e) {}
    if (toggle) toggle.addEventListener('change', function () {
      if (!toggle.checked) return;
      box.classList.add('seen');
      try { localStorage.setItem('sb_mb_seen', key); } catch (e) {}
      load();
    });
    var startY = null;
    box.querySelectorAll('[data-mb-grab]').forEach(function (grab) {
      grab.addEventListener('touchstart', function (e) { startY = e.touches[0].clientY; }, { passive: true });
      grab.addEventListener('touchmove', function (e) {
        if (startY !== null && e.touches[0].clientY - startY > 60 && toggle) { toggle.checked = false; startY = null; }
      }, { passive: true });
      grab.addEventListener('touchend', function () { startY = null; }, { passive: true });
    });
  }
  document.addEventListener('stockbot:pagecontentready', fab);
  document.addEventListener('stockbot:homedetailready', fab);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fab); else fab();
})();
