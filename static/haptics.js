/* 觸覺回饋：點重要按鈕時手機輕震一下。
 *
 * iPhone 的 Safari 不支援 navigator.vibrate；iOS 18 起 Safari 內建的
 * <input type="checkbox" switch> 開關在切換時會有系統觸覺回饋，
 * 所以在使用者點擊的當下切換一個看不見的開關來借用它。
 * Android 直接用 navigator.vibrate。不支援的裝置什麼都不會發生。
 *
 * 只在使用者手指點下去的那一刻有效（瀏覽器規定），背景更新不會震動。
 * 頁面要加新的觸覺按鈕：在元素上加 data-haptic 即可。
 */
(function () {
  'use strict';
  if (window.__stockbotHaptics) return;

  var TARGETS = [
    '[data-haptic]',
    '.app-bottom-nav a',
    '.push-switch-input',
    '[data-push-enable]',
    '[data-push-test]',
    '.market-add-form button[type="submit"]',
    'form[action^="/web/watchlist"] button[type="submit"]',
    '[data-p2-buy]',
    '[data-p2-sell]',
    'form[action^="/web/positions"] button[type="submit"]'
  ].join(',');

  var busy = false;
  var last = 0;

  function tap() {
    var now = Date.now();
    if (busy || now - last < 120) return;  // 點 label 會連帶觸發 input 的 click，只震一次
    last = now;
    if (typeof navigator.vibrate === 'function') {
      try { navigator.vibrate(12); } catch (e) {}
      return;
    }
    busy = true;
    try {
      var label = document.createElement('label');
      label.setAttribute('aria-hidden', 'true');
      label.style.display = 'none';
      var input = document.createElement('input');
      input.type = 'checkbox';
      input.setAttribute('switch', '');
      label.appendChild(input);
      document.head.appendChild(label);
      label.click();
      document.head.removeChild(label);
    } catch (e) {
      // 不支援就安靜略過
    } finally {
      busy = false;
    }
  }

  document.addEventListener('click', function (event) {
    if (busy || !event.isTrusted) return;
    var el = event.target && event.target.closest ? event.target.closest(TARGETS) : null;
    if (!el) {
      // 點在開關那一列（label）也算
      var row = event.target && event.target.closest ? event.target.closest('label.push-row') : null;
      if (!row) return;
    } else if (el.disabled) {
      return;
    }
    tap();
  }, true);

  window.__stockbotHaptics = tap;
})();
