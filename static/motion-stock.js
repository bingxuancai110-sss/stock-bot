/*
 * 個股概況：點開每一塊時，裡面的圖和數字自己的進場。每次點開都播，選股頁的內頁用同一套版型，也會一起動。
 * 1. 營收、獲利、法人買賣的長條從零那條線長出來，數字跟著跑。
 * 2. 估值、支撐壓力：圓點從最左邊滑到現在的位置。
 * 3. 大家的成本：K 線由左往右畫，壓力和支撐線接著拉出來，賺錢和套牢的比例往右推滿。
 * 4. 檢查項目一項一項打勾，跟別檔比的表格一列一列出來。
 */
(function () {
  'use strict';
  if (window.StockBotStock || !window.StockBotStage) return;
  window.StockBotStock = true;
  var stage = window.StockBotStage;
  var OUT = 'cubic-bezier(.22,.8,.26,1)', MOVE = 'cubic-bezier(.45,.05,.3,1)', SPRING = 'cubic-bezier(.2,1.2,.35,1)';
  function list(nodes) { return Array.prototype.slice.call(nodes); }
  function play(node, frames, ms, delay, ease) { if (node) node.animate(frames, { duration: ms, delay: delay || 0, easing: ease || OUT, fill: 'backwards' }); }
  function rise(nodes, step, wait) { list(nodes).forEach(function (node, i) { play(node, [{ opacity: 0, translate: '0 14px' }, { opacity: 1, translate: '0 0' }], 280, (wait || 0) + i * step); }); }
  function wipe(node, ms, wait) { play(node, [{ clipPath: 'inset(-20px 100% -20px -4px)' }, { clipPath: 'inset(-20px -4px)' }], ms, wait, MOVE); }

  /* ---------- 每次點開都重播 ---------- */
  document.addEventListener('click', function (event) {
    var head = event.target.closest && event.target.closest('.sp-qa summary,#wb-rows summary'), box = head && head.parentElement;
    if (box) requestAnimationFrame(function () { if (box.open) stage.again(box); });
  }, true);

  /* ---------- 1. 長條 ---------- */
  function bars(svg) {
    var rects = list(svg.querySelectorAll('rect')).filter(function (r) { return /wbv-b-|wbf-(up|down|soft|flat)/.test(r.getAttribute('class') || ''); });
    if (!rects.length) return;
    var boxes = rects.map(function (r) { var y = +r.getAttribute('y'), h = +r.getAttribute('height'); return { x: +r.getAttribute('x'), top: y, low: y + h }; });
    // 零那條線：最多長條貼著的那個高度。往下的長條要從上緣長。
    var votes = {}, zero = 0, most = 0;
    boxes.forEach(function (b) { [b.top, b.low].forEach(function (y) { var k = Math.round(y); votes[k] = (votes[k] || 0) + 1; if (votes[k] > most) { most = votes[k]; zero = k; } }); });
    var width = svg.viewBox.baseVal.width || 1;
    rects.forEach(function (rect, i) {
      var at = Math.abs(boxes[i].top - zero) < 1.5 ? '50% 0' : '50% 100%';
      play(rect, [{ transform: 'scaleY(0)', transformBox: 'fill-box', transformOrigin: at }, { transform: 'scaleY(1)', transformBox: 'fill-box', transformOrigin: at }], 420, boxes[i].x / width * 420, SPRING);
    });
    list(svg.querySelectorAll('text[class*="wbv-t-"]')).forEach(function (text) {
      play(text, [{ opacity: 0, translate: '0 8px' }, { opacity: 1, translate: '0 0' }], 280, 200 + (+text.getAttribute('x') || 0) / width * 420);
    });
  }
  function facts(box) { list(box.querySelectorAll('b')).forEach(function (value, i) { stage.count(value, 700, i * 60); }); }

  /* ---------- 2. 圓點 ---------- */
  function slide(track) {
    var dot = track.querySelector('u'), middle = track.querySelector('i');
    play(track, [{ clipPath: 'inset(-8px 100% -8px -10px)' }, { clipPath: 'inset(-8px -10px)' }], 420);
    play(dot, [{ left: '0%' }, { left: dot && dot.style.left }], 700, 120, MOVE);
    play(middle, [{ opacity: 0 }, { opacity: 1 }], 280, 420);
  }

  /* ---------- 3. 大家的成本 ---------- */
  function cost(svg) {
    // 圖自己不裁切，才能讓價格標籤留在外面。
    list(svg.querySelectorAll('.cb-k')).forEach(function (line) { play(line, [{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0)' }], 700, 0, MOVE); });
    list(svg.querySelectorAll('.cb-rule,.cb-now')).forEach(function (line, i) {
      play(line, [{ transform: 'scaleX(0)', transformOrigin: '0 0' }, { transform: 'scaleX(1)', transformOrigin: '0 0' }], 420, 420 + i * 120, MOVE);
    });
    list(svg.querySelectorAll('.cb-word,.cb-pill,.cb-pill-text')).forEach(function (word, i) { play(word, [{ opacity: 0 }, { opacity: 1 }], 280, 700 + i * 60); });
    play(svg.querySelector('rect:not([class])'), [{ opacity: 0 }, { opacity: 1 }], 420);
  }
  function plan(box) { rise(box.querySelectorAll('.cb-title,.cb-two > div,.za'), 60); }
  function split(bar) { wipe(bar, 700); if (bar.nextElementSibling) rise(bar.nextElementSibling.children, 60, 420); }

  /* ---------- 4. 檢查項目、比較表、清單 ---------- */
  function checks(box) {
    list(box.children).forEach(function (row, i) {
      play(row, [{ opacity: 0, translate: '0 14px' }, { opacity: 1, translate: '0 0' }], 280, i * 60);
      play(row.querySelector('i'), [{ transform: 'scale(0)' }, { transform: 'scale(1)' }], 420, 120 + i * 60, SPRING);
    });
  }
  function versus(table) {
    list(table.querySelectorAll('tbody tr')).forEach(function (row, i) {
      play(row, [{ opacity: 0, translate: '0 14px' }, { opacity: 1, translate: '0 0' }], 280, i * 60);
      list(row.querySelectorAll('td b')).forEach(function (value) { stage.count(value, 700, i * 60); });
    });
  }
  function rows(selector) { return function (box) { rise(box.querySelectorAll(selector), 60); }; }

  [['.wbv-svg', bars], ['.wbv-facts,.cb-stats', facts], ['.wbv-margins', rows(':scope > div')],
    ['.wbv-band,.wbf-road', slide], ['.wbv-rows', rows(':scope > details')],
    ['.cb-chart', cost], ['.cb-plan', plan], ['.cb-split', split], ['.cb-zones', rows('p')],
    ['.wbk-checks', checks], ['.vs-table', versus], ['.sp-news', rows('li')]
  ].forEach(function (act) { stage.add(act[0], act[1], 600000, true); });
})();
