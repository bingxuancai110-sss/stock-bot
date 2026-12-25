/* 網站風格：點一下就立即套用，並在背景自動儲存到帳號。只處理風格表單，不攔截其他表單。 */
(function () {
  'use strict';
  if (window.StockBotThemeSettings) return;
  window.StockBotThemeSettings = true;
  var valid = ['mist', 'night', 'paper', 'vivid', 'glass', 'neon', 'pop'];
  var timeoutMs = 22000;
  var switchTimer = null;

  function statusBox(form) {
    var box = form.querySelector('[data-theme-status]');
    if (!box) {
      box = document.createElement('span');
      box.className = 'settings-theme-live';
      box.dataset.themeStatus = '1';
      box.setAttribute('role', 'status');
      box.setAttribute('aria-live', 'polite');
      form.appendChild(box);
    }
    return box;
  }
  function status(form, state, text) {
    var box = statusBox(form);
    box.textContent = text;
    box.dataset.state = state;
  }
  function apply(theme) {
    if (valid.indexOf(theme) === -1) return;
    var root = document.documentElement;
    if (root.dataset.uiTheme === theme) return;
    if (spread(theme)) return;
    paint(theme);
  }
  // 新風格從手指點的地方像水一樣蓋過來；瀏覽器不支援就照舊淡過去。
  var tap = null;
  document.addEventListener('pointerdown', function (event) { tap = [event.clientX, event.clientY]; }, {passive: true, capture: true});
  function spread(theme) {
    var root = document.documentElement;
    if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches || document.hidden) return false;
    var x = tap ? tap[0] : innerWidth / 2, y = tap ? tap[1] : innerHeight / 2;
    var far = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    root.classList.add('sb-theme-spread');
    var move = document.startViewTransition(function () { paint(theme, true); });
    move.ready.then(function () {
      root.animate([{clipPath: 'circle(0 at ' + x + 'px ' + y + 'px)'}, {clipPath: 'circle(' + far + 'px at ' + x + 'px ' + y + 'px)'}],
        {duration: 700, easing: 'cubic-bezier(.45,.05,.3,1)', pseudoElement: '::view-transition-new(root)'});
    }).catch(function () { /* 被下一次切換打斷：直接顯示新的 */ });
    var done = function () { root.classList.remove('sb-theme-spread'); };
    move.finished.then(done, done);
    return true;
  }
  function paint(theme, quick) {
    var root = document.documentElement;
    // 短暫打開過渡動畫，讓換風格看得出變化。
    if (!quick) root.classList.add('sb-style-switching');
    clearTimeout(switchTimer);
    switchTimer = setTimeout(function () { root.classList.remove('sb-style-switching'); }, 400);
    root.dataset.uiTheme = theme;
    var option = document.querySelector('[data-settings-theme-form] input[value="' + theme + '"]');
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta && option && /^#[0-9a-f]{6}$/i.test(option.dataset.themeColor || '')) meta.content = option.dataset.themeColor;
  }
  function labelOf(form, theme) {
    var option = form.querySelector('[name="ui_theme"][value="' + theme + '"]');
    var label = option && option.closest('label') && option.closest('label').querySelector('b');
    return label ? label.textContent : theme;
  }
  function apiURL() {
    return new URL('/web/api/settings/theme', location.origin);
  }
  async function request(method, body, signal) {
    var controller = new AbortController(), timer = setTimeout(function () { controller.abort(); }, timeoutMs);
    if (signal) signal.addEventListener('abort', function () { controller.abort(); });
    try {
      var response = await fetch(apiURL(), {method: method, body: body, credentials: 'same-origin', cache: 'no-store', signal: controller.signal});
      if (response.status === 401) { var auth = new Error('登入已失效，請重新登入後再儲存。'); auth.rejected = true; throw auth; }
      if (!(response.headers.get('Content-Type') || '').includes('application/json')) {
        var unreadable = new Error(response.status === 403 ? '無法使用此設定，請重新整理並確認登入狀態。' : '未收到可確認的設定結果。');
        unreadable.rejected = response.status === 403;
        throw unreadable;
      }
      var data = await response.json();
      if (!response.ok || !data.ok || valid.indexOf(data.theme) === -1) {
        var error = new Error(data.message || '暫時無法確認風格。');
        error.rejected = data.state === 'rejected'; throw error;
      }
      return data;
    } finally { clearTimeout(timer); }
  }

  var pending = null;   // 目前這次儲存的 AbortController

  async function save(form, desired) {
    if (pending) pending.abort();
    var mine = new AbortController();
    pending = mine;
    var body = new FormData(form);
    body.set('ui_theme', desired);
    status(form, 'loading', '已套用「' + labelOf(form, desired) + '」，正在儲存…');
    try {
      var data = await request('POST', body, mine.signal);
      if (pending !== mine) return;
      status(form, 'success', '已套用並儲存：' + data.label + '。');
    } catch (error) {
      if (pending !== mine) return;
      if (error.rejected) {
        status(form, 'error', error.message);
        return;
      }
      // 回應掉了不代表沒存到：只讀取目前設定，不自動重送。
      try {
        var current = await request('GET');
        if (pending !== mine) return;
        if (current.theme === desired) status(form, 'success', '已套用並儲存：' + current.label + '。');
        else status(form, 'error', '畫面已換成「' + labelOf(form, desired) + '」，但帳號裡存的還是「' + current.label + '」；再點一次即可重試。');
      } catch (readError) {
        if (pending !== mine) return;
        status(form, 'waiting', '畫面已換好，但還沒確認是否存進帳號；網路恢復後再點一次即可。');
      }
    } finally {
      if (pending === mine) pending = null;
    }
  }

  function init(root) {
    var forms = (root || document).querySelectorAll('form[data-settings-theme-form]');
    forms.forEach(function (form) {
      if (form.dataset.instant !== '1') form.dataset.instant = '1';
    });
  }

  document.addEventListener('change', function (event) {
    var input = event.target;
    if (!input.matches || !input.matches('form[data-settings-theme-form] [name="ui_theme"]')) return;
    var form = input.form;
    form.dataset.instant = '1';
    apply(input.value);
    save(form, input.value);
  });

  // 沒有 JavaScript 時表單仍可正常送出；有 JavaScript 時改由上面的即時儲存處理。
  window.addEventListener('submit', function (event) {
    var form = event.target;
    if (!form.matches('form[data-settings-theme-form]')) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    var selected = form.querySelector('[name="ui_theme"]:checked');
    if (selected) { apply(selected.value); save(form, selected.value); }
  }, true);

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { init(); });
  else init();
  // 站內換頁是用片段載入，設定頁出現時再初始化一次。
  var queued = false;
  new MutationObserver(function () {
    if (queued) return;
    queued = true;
    requestAnimationFrame(function () { queued = false; init(); });
  }).observe(document.documentElement, {childList: true, subtree: true});
})();
