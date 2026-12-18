/* 觸覺回饋：點重要按鈕時手機輕震一下。
 *
 * iPhone：Safari 沒有 navigator.vibrate，用程式去切開關也不會震（實機測過）；
 * 只有「手指真的拨到」Safari 內建的 <input type="checkbox" switch> 才會有系統觸感。
 * 所以在每個目標按鈕上蓋一個幾乎透明的原生開關：手指點按鈕時其實拨到開關（手機震），
 * 再把這次點擊轉給底下的按鈕，按鈕照原本的功能運作。
 *
 * Android：直接用 navigator.vibrate。其他裝置什麼都不做。
 * 頁面要加新的觸覺按鈕：在元素上加 data-haptic 即可。
 */
(function () {
  'use strict';
  if (window.__stockbotHaptics) return;
  window.__stockbotHaptics = true;

  var TARGETS = [
    '[data-haptic]',
    '.app-bottom-nav a',
    '[data-push-enable]',
    '[data-push-test]',
    '.market-add-form button[type="submit"]',
    'form[action^="/web/watchlist"] button[type="submit"]',
    '[data-p2-buy]',
    '[data-p2-sell]',
    'form[action^="/web/positions"] button[type="submit"]'
  ].join(',');

  var ua = navigator.userAgent || '';
  var isIOS = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);

  if (!isIOS) {
    if (typeof navigator.vibrate !== 'function') return;
    document.addEventListener('click', function (event) {
      if (!event.isTrusted || !event.target.closest) return;
      var el = event.target.closest(TARGETS + ',.push-switch-input,label.push-row');
      if (el && !el.disabled) {
        try { navigator.vibrate(12); } catch (e) {}
      }
    }, true);
    return;
  }

  var style = document.createElement('style');
  style.textContent =
    '.hx-host{position:relative}' +
    'input.hx-cover{position:absolute!important;left:0!important;top:0!important;right:auto!important;bottom:auto!important;' +
    'width:100%!important;height:100%!important;min-width:0!important;min-height:0!important;max-width:none!important;' +
    'margin:0!important;padding:0!important;border:0!important;opacity:.02!important;z-index:3!important;' +
    'cursor:pointer;-webkit-tap-highlight-color:transparent;box-shadow:none!important;transform:none!important}';
  document.head.appendChild(style);

  function cover(el) {
    if (el.__hxCover || el.closest('.hx-cover')) return;
    el.__hxCover = true;
    if (window.getComputedStyle(el).position === 'static') el.classList.add('hx-host');
    var sw = document.createElement('input');
    sw.type = 'checkbox';
    sw.setAttribute('switch', '');
    sw.className = 'hx-cover';
    sw.tabIndex = -1;
    sw.setAttribute('aria-hidden', 'true');
    sw.addEventListener('click', function (event) {
      // 開關本身吃掉這次點擊（手機會震），再把點擊轉給底下的按鈕。
      event.stopPropagation();
      if (el.disabled || el.getAttribute('aria-disabled') === 'true') return;
      setTimeout(function () { el.click(); }, 0);
    });
    el.appendChild(sw);
  }

  function scan(root) {
    if (!root || !root.querySelectorAll) return;
    Array.prototype.forEach.call(root.querySelectorAll(TARGETS), cover);
  }

  // 通知卡片的開關本來就是 checkbox：直接變成原生開關，透明地蓋在畫出來的開關上。
  function nativeSwitches(root) {
    if (!root || !root.querySelectorAll) return;
    Array.prototype.forEach.call(root.querySelectorAll('.push-switch-input:not([switch])'), function (input) {
      input.setAttribute('switch', '');
      input.classList.add('hx-native');
    });
  }

  var pending = false;
  function rescan() {
    if (pending) return;
    pending = true;
    (window.requestAnimationFrame || setTimeout)(function () {
      pending = false;
      scan(document);
      nativeSwitches(document);
    });
  }

  function start() {
    rescan();
    // 頁面切換是原地換內容（不整頁重載），新出現的按鈕也要蓋上開關。
    new MutationObserver(rescan).observe(document.body, {childList: true, subtree: true});
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
