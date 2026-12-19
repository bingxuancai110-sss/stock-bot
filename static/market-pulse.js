/* 今日頁「大盤多空」：頁面先出來，再向伺服器拿這張卡的內容，不拖慢首頁。 */
(function () {
  'use strict';
  if (window.StockBotMarketPulse) return;
  var last = { at: 0, html: '' };
  function fill() {
    var box = document.querySelector('[data-market-pulse]:not([data-mp2-loaded])');
    if (!box) return;
    var body = box.querySelector('[data-market-pulse-body]');
    if (!body) return;
    box.setAttribute('data-mp2-loaded', '1');
    if (last.html && Date.now() - last.at < 60000) { body.innerHTML = last.html; return; }
    fetch('/web/api/market-pulse', { credentials: 'same-origin', headers: { 'Accept': 'text/html' } })
      .then(function (r) { return r.ok ? r.text() : Promise.reject(r.status); })
      .then(function (html) {
        last = { at: Date.now(), html: html };
        if (body.isConnected) body.innerHTML = html;
      })
      .catch(function () {
        if (body.isConnected) body.innerHTML = '<p class="mp2-empty">公開資料暫時讀不到，稍後再試。</p>';
      });
  }
  window.StockBotMarketPulse = { fill: fill };
  document.addEventListener('stockbot:pagecontentready', fill);
  document.addEventListener('stockbot:homedetailready', fill);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fill); else fill();
})();
