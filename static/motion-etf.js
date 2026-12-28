/*
 * 主動 ETF 各頁的數字和清單進場。圓環、長條、走勢圖由 active-etf-dashboard.js 自己畫，這裡只補它沒有的：
 * 1. 金額、張數、比例由 0 跑到定位。
 * 2. 操作日報、成分股、異動明細、持有比例一列一列上來。
 * 3. 切到單檔 ETF 的另一個分頁，或點開一檔日報，會重播那一塊。
 */
(function () {
  'use strict';
  if (window.StockBotEtfMotion || !window.StockBotStage) return;
  window.StockBotEtfMotion = true;
  var stage = window.StockBotStage, OUT = 'cubic-bezier(.22,.8,.26,1)', SPRING = 'cubic-bezier(.2,1.2,.35,1)';
  function list(nodes) { return Array.prototype.slice.call(nodes); }
  function play(node, frames, ms, delay, ease) { node.animate(frames, { duration: ms, delay: delay, easing: ease || OUT, fill: 'backwards' }); }

  // 只跑最裡面那層純文字的數字，外層的標籤和按鈕不動。
  function numbers(box) {
    list(box.querySelectorAll('b,strong,b span,strong span,.signal-hero span')).filter(function (node) { return !node.children.length; })
      .slice(0, 12).forEach(function (node, i) { stage.count(node, 700, Math.min(i, 6) * 60); });
  }
  function rise(rows, step) {
    rows.filter(stage.onScreen).slice(0, 12).forEach(function (row, i) { play(row, [{ opacity: 0, translate: '0 18px' }, { opacity: 1, translate: '0 0' }], 420, i * (step || 45)); });
  }
  function rows(selector) { return function (box) { rise(list(box.querySelectorAll(selector))); }; }
  function reports(box) {
    var items = list(box.children);
    rise(items, 60);
    items.filter(stage.onScreen).slice(0, 12).forEach(function (item, i) {
      list(item.querySelectorAll('.etf-report-index-row > *:not(.etf-report-fund) > *')).forEach(function (mark, k) {
        play(mark, [{ transform: 'scale(.6)', opacity: 0 }, { transform: 'scale(1)', opacity: 1 }], 280, 120 + i * 60 + k * 45, SPRING);
      });
    });
  }
  function shares(box) { rise(list(box.children), 60); numbers(box); }

  document.addEventListener('click', function (event) {
    var target = event.target.closest && event.target.closest('.active-etf-panels button,.lookup-view-switch button,.etf-report-index-row');
    var page = target && (target.matches('.etf-report-index-row') ? target.parentElement : target.closest('.active-etf'));
    if (page) requestAnimationFrame(function () { if (page.isConnected && page.open !== false) stage.again(page); });
  }, true);

  [['.etf-metrics,.signal-metrics,.signal-hero,.lookup-summary,.etf-report-summary', numbers],
    ['.etf-report-index-list', reports],
    ['.etf-legend,.lookup-ownership-list', shares],
    ['.etf-holdings-table tbody', rows('tr')],
    ['.etf-report tbody', rows('tr')],
    ['.lookup-roster', rows(':scope > li')],
    ['.lookup-day-detail ul', rows('li')]
  ].forEach(function (act) { stage.add(act[0], act[1], 8000, true); });
})();
