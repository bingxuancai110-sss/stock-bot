/* 頁面先出來，再補上 data-lazy-src 指定的區塊（個股分析的籌碼小分頁、季報等）。 */
(function () {
  'use strict';
  if (window.StockBotLazyPanels) return;
  function load() {
    document.querySelectorAll('[data-lazy-src]:not([data-lazy-state])').forEach(function (box) {
      box.setAttribute('data-lazy-state', 'loading');
      fetch(box.getAttribute('data-lazy-src'), { credentials: 'same-origin', headers: { 'Accept': 'text/html' } })
        .then(function (r) { return r.ok ? r.text() : Promise.reject(r.status); })
        .then(function (html) { if (box.isConnected) { box.innerHTML = html; box.setAttribute('data-lazy-state', 'done'); } })
        .catch(function () {
          if (box.isConnected) { box.innerHTML = '<p class="ck-empty">資料暫時讀不到，稍後再試。</p>'; box.setAttribute('data-lazy-state', 'error'); }
        });
    });
  }
  window.StockBotLazyPanels = { load: load };
  document.addEventListener('stockbot:pagecontentready', load);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', load); else load();
})();
