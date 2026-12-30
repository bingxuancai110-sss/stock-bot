/* 勳章獎勵：集滿一套送的主卡背景、走勢線特效、名字樣式。預覽、試用、換上都在這裡。 */
(function () {
  'use strict';
  if (window.StockBotRewards) return;
  var V = '2', WEAR = 'stockbot-medals-wear', TRIAL = 'stockbot-medals-trial';
  var still = matchMedia('(prefers-reduced-motion: reduce)'), synced = null, home = null, sheet = null, creator = null, place = null, fresh = false;
  var KINDS = { bg: '主卡背景', line: '走勢線', name: '排行榜名字' };

  function read(store, key) { try { return JSON.parse(store.getItem(key) || 'null'); } catch (e) { return null; } }
  function write(store, key, value) { try { value == null ? store.removeItem(key) : store.setItem(key, JSON.stringify(value)); } catch (e) { /* 無痕模式：只在這次有效 */ } }
  function need(tag, url) {
    if (document.querySelector(tag + '[data-md-need="' + url + '"]')) return document.querySelector(tag + '[data-md-need="' + url + '"]').wait;
    var el = document.createElement(tag); el.dataset.mdNeed = url;
    if (tag === 'link') { el.rel = 'stylesheet'; el.href = url; } else el.src = url;
    el.wait = new Promise(function (ok, no) { el.onload = ok; el.onerror = function () { el.remove(); no(new Error(url)); }; });
    document.head.appendChild(el);
    return el.wait;
  }
  function tools() { return Promise.all([need('script', '/static/medal-fx.js?v=' + V), need('script', '/static/medal-scene.js?v=' + V), need('link', '/static/medal-rewards.css?v=' + V), need('link', '/static/medal-names.css?v=' + V)]); }
  function ratio(most) { return Math.min(most, window.devicePixelRatio || 1); }
  function canvas(name, w, h, k) { var c = document.createElement('canvas'); c.className = name; c.width = Math.round(w * k); c.height = Math.round(h * k); c.setAttribute('aria-hidden', 'true'); return c; }

  /* ---------- 今日頁 ---------- */
  function trial() { var t = read(sessionStorage, TRIAL); if (t && t.until > Date.now()) return t; if (t) write(sessionStorage, TRIAL, null); return null; }
  function sampler(card) {
    var path = null, wide = 0, points = null;
    return function () {
      var now = card.querySelector('.duel-me');
      if (!now) return null;
      if (now === path && card.clientWidth === wide) return points;
      path = now; wide = card.clientWidth; points = [];
      var svg = now.ownerSVGElement, a = svg.getBoundingClientRect(), b = card.getBoundingClientRect(), k = a.width / svg.viewBox.baseVal.width, all = now.getTotalLength(), n = 300;
      for (var i = 0; i <= n; i++) { var p = now.getPointAtLength(all * i / n); points.push({ x: a.left - b.left - card.clientLeft + p.x * k, y: a.top - b.top - card.clientTop + p.y * k }); }
      return points;
    };
  }
  /* 創作者專屬的「創世」(只有管理員帳號會收到 creator)：試用別套時先讓開。 */
  function wantsCreator() { return !trial() && (read(localStorage, WEAR) || {}).creator === 'genesis'; }
  function flag(on) { document.documentElement.toggleAttribute('data-creator-look', !!on && !still.matches); }
  function genesis(card) {
    if (home) { home.kit.stop(); home = null; }
    if (creator && creator.card === card) return Promise.resolve();
    if (creator) { creator.kit.stop(); creator = null; }
    if (!card || !card.querySelector('.duel-top')) return Promise.resolve();
    // 剛進今日頁才演開場；同一頁背景換內容就直接給日出後的樣子。
    var intro = fresh; fresh = false;
    return Promise.all([need('script', '/static/creator-look.js?v=1'), need('link', '/static/medal-rewards.css?v=' + V), need('link', '/static/creator-look.css?v=1')]).then(function () {
      if (!card.isConnected || !wantsCreator() || creator && creator.card === card) return;
      creator = { card: card, kit: StockBotCreator.mount(card, sampler(card), { intro: intro }) };
    }).catch(function () { flag(false); /* 載不到就維持原本的卡片 */ });
  }
  function paint() {
    var card = document.querySelector('#hv2 > .hv2-sec.first'), t = trial(), w = t ? t.wear : read(localStorage, WEAR) || {}, key = [w.bg, w.line].join('|');
    flag(wantsCreator() || w.line);
    if (wantsCreator()) return genesis(card);
    if (creator) { creator.kit.stop(); creator = null; }
    if (home && (home.card !== card || home.key !== key)) { home.kit.stop(); home = null; }
    if (!card || !card.querySelector('.duel-top') || !w.bg && !w.line) return Promise.resolve();
    // 剛進今日頁、或剛開始試用才演開場；同一頁換內容就直接給開場後的樣子。
    var intro = fresh || t && !t.shown; fresh = false; if (t) { t.shown = true; write(sessionStorage, TRIAL, t); }
    return tools().then(function () {
      if (!card.isConnected || home && home.card === card) return;
      home = { card: card, key: key, kit: MedalScene.mount(card, sampler(card), { bg: w.bg, line: w.line, intro: intro }) };
      if (t) badge(t);
    }).catch(function () { flag(false); /* 載不到就維持原本的卡片 */ });
  }
  function badge(t) {
    var old = document.querySelector('.mr-trial'); if (old) old.remove();
    var box = document.createElement('div'); box.className = 'mr-trial'; box.innerHTML = '<span></span><button type="button">結束</button>';
    document.body.append(box);
    function end() { clearInterval(clock); box.remove(); write(sessionStorage, TRIAL, null); if (home) paint(); }
    function step() { var left = Math.ceil((t.until - Date.now()) / 1000); if (left <= 0) return end(); box.hidden = !document.getElementById('hv2'); box.firstChild.textContent = '試用中，剩 ' + left + ' 秒'; }
    var clock = setInterval(step, 500); step(); box.lastChild.onclick = end;
  }
  /* ---------- 存、同步 ---------- */
  function took(data) { synced = data; write(localStorage, WEAR, data.wear || {}); }
  function sync() {
    if (synced || !window.fetch) return;
    synced = {};
    fetch('/web/api/medals/wear', { credentials: 'same-origin', headers: { Accept: 'application/json' } }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) { var was = JSON.stringify(read(localStorage, WEAR) || {}); took(data); if (was !== JSON.stringify(data.wear || {})) paint(); })
      .catch(function () { synced = null; });
  }
  function save(kind, id, csrf) {
    var form = new FormData(); form.append('csrf_token', csrf); form.append('kind', kind); form.append('id', id);
    return fetch('/web/api/medals/wear', { method: 'POST', body: form, credentials: 'same-origin' }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (data) { took(data); paint(); return data.wear || {}; });
  }

  /* ---------- 看獎勵：真的在動的預覽 ---------- */
  // 走勢線放在和今日頁一樣的左右位置，光和背景才對得上。
  var MINE = [34, 42, 39, 48, 44, 57, 50, 61, 55, 47, 38, 44, 33, 40, 52, 49, 63, 58, 70, 66, 79, 75, 88];
  function sample(w) {
    var n = MINE.length - 1, out = [], g = function (i) { return MINE[Math.max(0, Math.min(n, i))]; };
    for (var i = 0; i < n; i++) for (var k = 0; k < 14; k++) { var t = k / 14, a = g(i - 1), b = g(i), c = g(i + 1), d = g(i + 2); out.push({ x: w * (MedalScene.X0 + (i + t) / n * (MedalScene.X1 - MedalScene.X0)), y: 232 - (.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t * t * t) - 20) * 1.75 }); }
    return out;
  }
  function open(set, pack) {
    if (sheet) return;
    tools().then(function () {
      if (sheet) return;
      var box = sheet = document.createElement('dialog'), wear = pack.wear, kinds = Object.keys(KINDS).filter(function (k) { return set.reward[k]; });
      box.className = 'mr-sheet'; box.setAttribute('aria-label', set.group + '的獎勵');
      box.innerHTML = '<div class="mr-head"><h2></h2><button type="button" class="mr-x" aria-label="關閉">✕</button></div><div class="mr-card"><small>今天賺</small><b>+35,500</b><svg aria-hidden="true"><path class="duel-me" fill="none"/></svg><em>示範數字</em></div>' +
        '<div class="mr-list"></div><p class="mr-say"></p><button type="button" class="mr-go"></button>';
      var q = function (s) { return box.querySelector(s); };
      q('h2').textContent = set.done ? set.group + '集滿了' : set.group + '集滿 5 枚送';
      document.body.append(box); box.showModal();
      if (window.StockBotMotion) StockBotMotion.attach(box, q('.mr-head'));
      var card = q('.mr-card'), pts = sample(card.clientWidth), kit;
      q('path').setAttribute('d', 'M' + pts.map(function (p) { return p.x.toFixed(1) + ' ' + p.y.toFixed(1); }).join('L'));
      kit = MedalScene.mount(card, function () { return pts; }, { bg: set.reward.bg, line: set.reward.line, intro: true });
      function rows() {
        q('.mr-list').innerHTML = '';
        kinds.forEach(function (k) {
          var id = set.reward[k], on = wear[k] === id, row = document.createElement('div'); row.className = 'mr-row';
          var text = document.createElement('div'), b = document.createElement('b'), s = document.createElement('small');
          s.textContent = KINDS[k]; b.textContent = pack.names[k][id]; if (k === 'name') { b.className = 'lb-nm'; b.dataset.mdName = id; }
          text.append(s, b); row.append(text);
          if (set.done) row.append(button(on ? '拿下來' : '換上', !on, function (me) {
            me.disabled = true;
            save(k, on ? '' : id, pack.csrf).then(function (now) { wear = pack.wear = now; rows(); }).catch(function () { me.disabled = false; q('.mr-say').textContent = '沒有存成功，再按一次試試。'; });
          }));
          q('.mr-list').append(row);
        });
      }
      function button(label, main, act) { var b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.className = main ? 'is-main' : ''; b.onclick = function () { act(b); }; return b; }
      rows();
      q('.mr-say').textContent = set.done ? '不同套的獎勵可以混搭。' : '已經 ' + set.have + ' 枚，還差 ' + (set.total - set.have) + ' 枚。';
      var go = q('.mr-go'); go.textContent = set.done ? '去今日頁看' : '在我的今日頁試用 30 秒';
      go.onclick = function () {
        if (!set.done) write(sessionStorage, TRIAL, { until: Date.now() + 32000, wear: { bg: set.reward.bg, line: set.reward.line } });
        if (document.getElementById('hv2')) return close(function () { paint(); scrollTo({ top: 0, behavior: 'smooth' }); });
        close(function () { var a = document.createElement('a'); a.href = '/web/portfolio'; a.dataset.appNav = '1'; document.body.append(a); a.click(); a.remove(); });
      };
      function close(then) {
        if (sheet !== box) return; sheet = null;
        var end = function () { kit.stop(); box.remove(); if (then) then(); };
        box.addEventListener('close', end, { once: true });
        if (window.StockBotMotion) StockBotMotion.close(box); else box.close();
      }
      q('.mr-x').onclick = function () { close(); };
      box.addEventListener('cancel', function (e) { e.preventDefault(); close(); });
      box.addEventListener('close', function () { if (sheet === box) { sheet = null; kit.stop(); box.remove(); } });
      box.addEventListener('click', function (e) { if (e.target === box) close(); });
    }).catch(function () { /* 載不到就不開 */ });
  }

  /* ---------- 勳章頁的成就卡 ---------- */
  function cards() {
    var list = document.querySelectorAll('[data-md-card]:not([data-ready])'); if (!list.length) return;
    list.forEach(function (c) { c.dataset.ready = '1'; });
    tools().then(function () {
      list.forEach(function (c) {
        var k = ratio(2), w = c.clientWidth, h = c.clientHeight; if (!w) return;
        // 小卡只要一張圖：畫完就放掉，手機上同時開著的 WebGL 有上限。
        var art = canvas('', w, h, k); art.width = w * k; art.height = h * k;
        try { Skins.card(art, Number(c.dataset.mdCard))(0, [0, 0]); } catch (e) { return; }
        c.width = art.width; c.height = art.height; c.getContext('2d').drawImage(art, 0, 0); Skins.free(art); c.classList.add('is-drawn');
      });
    }).catch(function () { /* 沒有光澤也看得到底色 */ });
  }

  var LEVELS = [[0, '藍卡'], [1, '銀卡'], [3, '金卡'], [5, '虹彩卡'], [8, '黑卡']];
  document.addEventListener('stockbot:medalsets', function (e) {
    var top = document.querySelector('#medal-wall .md-top'); if (!top) return;
    var done = e.detail.filter(function (s) { return s.done; }).length, at = 0;
    LEVELS.forEach(function (l, i) { if (done >= l[0]) at = i; });
    var next = LEVELS[at + 1], text = top.querySelectorAll('.md-level small');
    top.querySelector('.md-level b').textContent = LEVELS[at][1];
    text[0].textContent = '集滿 ' + done + ' / ' + e.detail.length + ' 套';
    text[1].textContent = next ? '再集滿 ' + (next[0] - done) + ' 套，換' + next[1] : '八套全部集滿';
    if (Number(top.dataset.level) === at) return;
    var card = top.querySelector('[data-md-card]'); top.dataset.level = card.dataset.mdCard = at; delete card.dataset.ready; cards();
  });

  /* 勳章頁最上面那張「創作者專屬」 */
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-md-creator]'); if (!b || b.disabled) return;
    var on = b.getAttribute('aria-pressed') !== 'true', say = b.querySelector('em'); b.disabled = true;
    save('creator', on ? 'genesis' : '', b.dataset.csrf).then(function () { b.setAttribute('aria-pressed', String(on)); say.textContent = on ? '拿下來' : '換上'; })
      .catch(function () { say.textContent = '再按一次'; }).then(function () { b.disabled = false; });
  });

  // 進場的光點動畫 (page-anim.js) 看這個記號讓開，原本的白線也先藏起來，不會閃一下。
  var hide = document.createElement('style'); hide.textContent = ':root[data-creator-look] #hv2 .duel-me{opacity:0!important}'; document.head.appendChild(hide);
  var worn = trial() ? trial().wear : read(localStorage, WEAR) || {}; flag(wantsCreator() || worn.line);
  function ready() { fresh = fresh || place !== location.pathname; place = location.pathname; cards(); if (document.getElementById('hv2')) { sync(); } paint(); }
  window.StockBotRewards = { open: open, took: took };
  document.addEventListener('stockbot:pagecontentready', ready);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready, { once: true }); else ready();
})();
