/* 這一頁有什麼，記在 data-sb-has 上給樣式用。
 *
 * 以前樣式直接寫「#app-page-content:has(.rows > .position-card) …」。那種寫法在動畫期間，畫面上
 * 只要有任何東西變動，瀏覽器就得把整頁重新比對一次，持股頁每一格要多花十幾毫秒，所以會掉格。
 * 改成內容真的換了才記一次。新樣式要看「整頁有沒有某東西」時，在 PAGE 加一行，不要再用 :has()。
 */
(function () {
  'use strict';
  var main = document.getElementById('app-page-content');
  if (!main || !window.MutationObserver || window.StockBotPageFlags) return;
  window.StockBotPageFlags = true;
  var shell = document.getElementById('stockbot-shell');
  var PAGE = {
    positions: '.rows > .position-card',
    premarket: '.premarket-market-card',
    'home-empty': '#hv2[data-home-empty]'
  };
  var ROWS = {'card-child': ':scope > .position-card', card: '.position-card', 'p3-card': '.p3-card'};

  function put(node, names) {
    if (!node) return;
    var value = names.join(' ');
    if ((node.getAttribute('data-sb-has') || '') === value) return;
    if (value) node.setAttribute('data-sb-has', value); else node.removeAttribute('data-sb-has');
  }
  function found(root, table) {
    return Object.keys(table).filter(function (name) { return root.querySelector(table[name]); });
  }
  function read() {
    var page = found(main, PAGE);
    put(main, page);
    put(shell, page.indexOf('positions') < 0 ? [] : ['positions']);
    var rows = main.querySelectorAll('.rows');
    for (var i = 0; i < rows.length; i++) put(rows[i], found(rows[i], ROWS));
    var body = [];
    if (main.querySelector('.notice-center')) body.push('notice');
    if (main.getAttribute('aria-busy') !== 'true' && main.querySelector('#industry-map')) body.push('industry');
    // 內容自己已經有返回鍵的頁面，頁首那顆就收起來，免得兩顆。
    if (main.querySelector('.sp-back, .im-back, .ac-back, .sfx-back, .notice-home-link')) body.push('ownback');
    put(document.body, body);
  }
  // 觀察器在畫面畫出來之前就會跑，樣式不會晚一拍。
  new MutationObserver(read).observe(main, {childList: true, subtree: true});
  new MutationObserver(read).observe(main, {attributes: true, attributeFilter: ['aria-busy']});
  read();
})();
