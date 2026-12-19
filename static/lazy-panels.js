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
          if (!box.isConnected) return;
          box.innerHTML = box.hasAttribute('data-lazy-quiet') ? '' : '<p class="ck-empty">資料暫時讀不到，稍後再試。</p>';
          box.setAttribute('data-lazy-state', 'error');
        });
    });
  }
  window.StockBotLazyPanels = { load: load };
  document.addEventListener('stockbot:pagecontentready', load);
  // 有些頁面（持股頁）用自己的方式換內容，不一定發出上面的事件；有新節點出現就再找一次。
  var pending = 0;
  new MutationObserver(function () {
    if (pending) return;
    pending = setTimeout(function () { pending = 0; load(); }, 120);
  }).observe(document.documentElement, { childList: true, subtree: true });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', load); else load();
})();
