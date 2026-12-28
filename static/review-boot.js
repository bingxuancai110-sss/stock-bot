/* 回顧的入口，全站都會載入所以只放最少的東西：
   打開今日頁時問一次有沒有剛出來的回顧，有就直接播，每一份只跳一次；播放器和畫面用到才下載。 */
(function () {
  'use strict';
  var PLAYER = '/static/review/player.js?v=1', asking = false, asked = 0;
  function key() { return 'stockbot-review-seen:' + (document.body.dataset.sbUser || ''); }
  function seen() { try { return JSON.parse(localStorage.getItem(key())) || []; } catch (e) { return []; } }
  function mark(ids) {
    var old = seen();
    if (ids.every(function (id) { return old.indexOf(id) >= 0; })) return;      // 記過了，不用再送
    try { localStorage.setItem(key(), JSON.stringify(ids.concat(old).filter(function (id, i, all) { return all.indexOf(id) === i; }).slice(0, 9))); } catch (e) { /* 存不了就靠伺服器記 */ }
    fetch('/web/api/review/due', {method: 'POST', credentials: 'same-origin', keepalive: true, body: new URLSearchParams({seen: ids.join(',')})}).catch(function () {});
  }
  function play(id, data) { return import(PLAYER).then(function (player) { return player.open(id, data); }); }

  // 導覽中、有別的視窗開著、不在今日頁：先不跳。
  function free() {
    return !document.hidden && document.body.dataset.appView === 'portfolio' && !document.body.classList.contains('auth-entry-page')
      && !document.documentElement.classList.contains('sb-nq-touring') && !/(^|; )sb_tour=pending/.test(document.cookie) && !document.querySelector('dialog[open],.sb-pi')
      && !/(^|; )sb_login=1/.test(document.cookie);      // 剛登入先問要不要收通知（push-invite.js）
  }
  function check() {
    if (asking || Date.now() - asked < 600000 || !free()) return;
    asking = true; asked = Date.now();
    var ids = [];
    fetch('/web/api/review/due?seen=' + encodeURIComponent(seen().join(',')), {credentials: 'same-origin', headers: {Accept: 'application/json'}})
      .then(function (r) { return r.ok ? r.json() : {ids: []}; })
      .then(function (body) {
        ids = body.ids || [];
        if (!ids.length) return null;
        return import(PLAYER).then(function (player) {
          return player.load(ids[0]).then(function (data) {
            if (!free()) { asked = 0; return; }      // 等資料時離開了，下次再跳
            mark(ids);
            player.open(ids[0], data);
          });
        });
      })
      .catch(function () { /* 讀不到就不跳，通知台還有 */ })
      .then(function () { asking = false; });
  }
  function arrive() {
    if (document.querySelector('[data-review-strips]')) import('/static/review/strips.js?v=1').then(function (list) { list.draw(); }).catch(function () {});
    var auto = document.querySelector('[data-review-auto]');
    if (auto) { var id = auto.dataset.reviewAuto; auto.removeAttribute('data-review-auto'); mark([id]); play(id); return; }
    setTimeout(check, 1200);
  }
  document.addEventListener('click', function (e) {
    if (e.button || e.metaKey || e.ctrlKey) return;
    var button = e.target.closest('[data-review-open]'), link = !button && e.target.closest('a[href*="/web/review?open="]');
    var id = button ? button.dataset.reviewOpen : link && new URL(link.href).searchParams.get('open');
    if (!id) return;
    e.preventDefault(); e.stopPropagation();
    play(id).catch(function () { location.href = '/web/review?open=' + encodeURIComponent(id); });
    mark([id]);
  }, true);
  document.addEventListener('stockbot:pagecontentready', arrive);
  document.addEventListener('sb-invite-done', function () { setTimeout(check, 1200); });
  document.addEventListener('visibilitychange', function () { if (!document.hidden) check(); });
  if (document.readyState === 'complete') arrive(); else addEventListener('load', arrive);
})();
