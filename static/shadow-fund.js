/* 影子基金：一頁載入全部分頁（總覽、成分股、操作日報、績效、帳本、策略），
 * 點分頁只切換顯示，不再向伺服器重新要頁面。網址同步換成該分頁，重新整理或分享仍停在同一頁。 */
(function () {
  'use strict';
  if (window.__stockbotShadowTabs) return;
  window.__stockbotShadowTabs = true;

  // 分頁列黏在頂部標題列下方：量一次標題列高度（主畫面 App 有瀏海安全區，高度會不同）。
  function measureHeader() {
    var header = document.querySelector('.app-header');
    var height = header ? Math.round(header.getBoundingClientRect().height) : 0;
    document.documentElement.style.setProperty('--sf-sticky-top', (height || 60) + 'px');
  }

  function show(key, link) {
    var nav = link.closest('.sf-tabs');
    var lab = link.closest('.sf-lab');
    if (!nav || !lab) return false;
    var panel = lab.querySelector('[data-sf-panel="' + key + '"]');
    if (!panel) return false;
    Array.prototype.forEach.call(lab.querySelectorAll('[data-sf-panel]'), function (item) {
      item.hidden = item !== panel;
    });
    Array.prototype.forEach.call(nav.querySelectorAll('[data-sf-tab]'), function (item) {
      item.setAttribute('aria-current', item === link ? 'page' : 'false');
      item.classList.toggle('is-on', item === link);
    });
    try {
      var url = new URL(link.href, location.href);
      history.replaceState(history.state, '', url.pathname + url.search);
    } catch (ignore) {}
    // 分頁列已經黏在上方時，捲回內容開頭，免得停在上一個分頁的中段。
    var top = nav.getBoundingClientRect().top;
    var sticky = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--sf-sticky-top')) || 60;
    if (top <= sticky + 1) {
      var target = window.scrollY + panel.getBoundingClientRect().top - sticky - nav.offsetHeight - 8;
      window.scrollTo({ top: Math.max(0, target), behavior: 'instant' });
    }
    return true;
  }

  // 在 window 的捕獲階段處理，比站內路由（document 上的點擊監聽）先拿到點擊。
  window.addEventListener('click', function (event) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var link = event.target.closest && event.target.closest('.sf-tabs a[data-sf-tab]');
    if (!link) return;
    if (show(link.dataset.sfTab, link)) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);

  measureHeader();
  window.addEventListener('resize', measureHeader, { passive: true });
  document.addEventListener('stockbot:pagecontentready', measureHeader);
})();
