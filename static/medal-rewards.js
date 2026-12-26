/* 勳章獎勵：集滿一套送的主卡背景、走勢線特效、名字樣式、慶祝動畫。預覽、試用、換上都在這裡。 */
(function () {
  'use strict';
  if (window.StockBotRewards) return;
  var V = '1', WEAR = 'stockbot-medals-wear', TRIAL = 'stockbot-medals-trial', PARTY = 'stockbot-medals-party';
  var still = matchMedia('(prefers-reduced-motion: reduce)'), synced = null, home = null, sheet = null;
  var KINDS = { bg: '主卡背景', line: '走勢線', name: '排行榜名字', party: '慶祝動畫' };
  var VEIL = { rain: .12, dawn: .08, snow: .14, city: .06, mint: .2, onyx: .1 };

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
  function tools() { return Promise.all([need('script', '/static/medal-fx.js?v=' + V), need('link', '/static/medal-rewards.css?v=' + V), need('link', '/static/medal-names.css?v=' + V)]); }
  function ratio(most) { return Math.min(most, window.devicePixelRatio || 1); }
  function canvas(name, w, h, k) { var c = document.createElement('canvas'); c.className = name; c.width = Math.round(w * k); c.height = Math.round(h * k); c.setAttribute('aria-hidden', 'true'); return c; }

  /* 一張卡上的三層：背景 (最底)、走勢線、慶祝。line() 回傳目前走勢線的取樣點。 */
  function dress(card, line) {
    var bg = null, bgId = '', lineId = '', back = null, veil = null, fx = null, effect = null, party = null, raf = 0, before = 0, lastBg = 0, start = performance.now(), touched = start, seen = true;
    var eye = window.IntersectionObserver && new IntersectionObserver(function (e) { seen = e[e.length - 1].isIntersecting; wake(); });
    if (eye) eye.observe(card);
    function size() { return [card.clientWidth, card.clientHeight]; }
    function wake() { touched = performance.now(); if (!raf && card.isConnected) { before = 0; raf = requestAnimationFrame(tick); } }
    function tick(now) {
      raf = 0;
      if (!card.isConnected) { stop(); return; }
      if (document.hidden || !seen) return;
      var dt = Math.min(.04, (now - (before || now)) / 1000), box = size(); before = now;
      if (back && bg && (Math.abs(back.w - box[0]) > 1 || Math.abs(back.h - box[1]) > 1)) fit(back, box);
      if (bg && now - lastBg > 32) { lastBg = now; bg(12 + Math.max(0, now - start) / 1000); }
      if (effect) {
        if (fx.w !== box[0] || fx.h !== box[1]) fit(fx, box);
        var points = line(), pen = clear(fx);
        if (points && points.length > 1) effect(pen, points, Math.max(0, now - fx.born) / 1000, dt);
      }
      if (party) {
        party.t += dt;
        var brush = clear(party.c);
        if (!party.f(brush, party.t, dt)) { party.c.remove(); party = null; }
      }
      // 沒人動手機一分鐘就停在原地，省電；碰一下再動。
      if ((bg || effect || party) && !still.matches && now - touched < 60000) raf = requestAnimationFrame(tick);
    }
    function fit(c, box) { c.width = Math.round(box[0] * c.k); c.height = Math.round(box[1] * c.k); c.w = box[0]; c.h = box[1]; }
    function clear(c) { var x = c.getContext('2d'); x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, c.width, c.height); x.setTransform(c.k, 0, 0, c.k, 0, 0); x.globalAlpha = 1; x.lineJoin = x.lineCap = 'round'; return x; }
    function layer(name, most) { var b = size(), k = ratio(most), c = canvas(name, b[0], b[1], k); c.k = k; c.w = b[0]; c.h = b[1]; return c; }
    function setBg(id) {
      if (id === bgId) return; bgId = id;
      if (back) { Skins.free(back); back.remove(); veil.remove(); back = veil = bg = null; }
      card.classList.toggle('mr-bg', !!id);
      if (!id) return;
      back = layer('mr-back', 1.5); veil = document.createElement('div'); veil.className = 'mr-veil'; veil.style.setProperty('--v', VEIL[id] || 0);
      card.prepend(back, veil);
      try { bg = Skins.skin(back, id); bg(12); } catch (e) { back.remove(); veil.remove(); back = veil = bg = null; card.classList.remove('mr-bg'); }
      if (back) back.addEventListener('webglcontextlost', function () { if (back === this) setBg(''); });
    }
    function setLine(id) {
      if (id === lineId) return; lineId = id;
      if (fx) { fx.remove(); fx = effect = null; }
      card.classList.toggle('mr-line', !!id && !still.matches);
      if (!id || still.matches) return;
      fx = layer('mr-fx', 2); fx.born = performance.now(); effect = RewardFx.line(id); card.append(fx);
    }
    function celebrate(id) {
      if (party) { party.c.remove(); party = null; }
      if (!id || still.matches) return;
      var c = layer('mr-fx mr-party', 2); card.append(c); party = { c: c, t: 0, f: RewardFx.party(id, c.w, c.h) }; wake();
    }
    function stop() { cancelAnimationFrame(raf); raf = 0; if (eye) eye.disconnect(); document.removeEventListener('visibilitychange', wake); removeEventListener('pointerdown', wake); if (back) Skins.free(back); }
    document.addEventListener('visibilitychange', wake); addEventListener('pointerdown', wake, { passive: true });
    return { set: function (w) { setBg(w.bg || ''); setLine(w.line || ''); wake(); }, party: celebrate, stop: stop, wake: wake };
  }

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
  function paint() {
    var card = document.querySelector('#hv2 > .hv2-sec.first'), t = trial(), w = t ? t.wear : read(localStorage, WEAR) || {};
    if (home && home.card !== card) { home.kit.stop(); home = null; }
    if (!card || !card.querySelector('.duel-top') || (!home && !w.bg && !w.line && !w.party)) return Promise.resolve();
    return tools().then(function () {
      if (!card.isConnected) return;
      if (!home) home = { card: card, kit: dress(card, sampler(card)), key: '' };
      var key = [w.bg, w.line].join('|'), it = home;
      if (it.key !== key) {
        it.key = key;
        // 走勢線的進場動畫先跑完 (page-anim.js)，特效再接手。
        it.kit.set({ bg: w.bg });
        clearTimeout(it.wait);
        if (w.line) it.wait = setTimeout(function () { if (home === it) it.kit.set({ bg: w.bg, line: w.line }); }, it.warm ? 0 : 1500);
        it.warm = true;
      }
      if (t) badge(t); else cheer(w.party);
    }).catch(function () { /* 載不到就維持原本的卡片 */ });
  }
  function badge(t) {
    var old = document.querySelector('.mr-trial'); if (old) old.remove();
    var box = document.createElement('div'); box.className = 'mr-trial'; box.innerHTML = '<span></span><button type="button">結束</button>';
    document.body.append(box);
    function end() { clearInterval(clock); box.remove(); write(sessionStorage, TRIAL, null); if (home) paint(); }
    function step() { var left = Math.ceil((t.until - Date.now()) / 1000); if (left <= 0) return end(); box.hidden = !document.getElementById('hv2'); box.firstChild.textContent = '試用中，剩 ' + left + ' 秒'; }
    var clock = setInterval(step, 500); step(); box.lastChild.onclick = end;
    if (!t.shown && t.wear.party) { t.shown = true; write(sessionStorage, TRIAL, t); setTimeout(function () { if (home) home.kit.party(t.wear.party); }, 1200); }
  }
  // 收盤後今天有賺：第一次看到今日頁時慶祝一次。
  function cheer(id) {
    var money = document.querySelector('#hv2 [data-home-today-money].up'), label = document.querySelector('#hv2 [data-home-today-label]');
    if (!id || !money || !label) return;
    var now = new Date(Date.now() + 8 * 3600000), clock = now.getUTCHours() * 60 + now.getUTCMinutes(), day = label.dataset.day || '';
    if (/今/.test(day)) { if (clock < 13 * 60 + 35) return; day = (now.getUTCMonth() + 1) + '/' + now.getUTCDate(); }
    if (read(localStorage, PARTY) === day) return;
    var it = home;
    setTimeout(function go() {
      if (home !== it || !it.card.isConnected) return;
      if (document.hidden || (window.StockBotMedals && StockBotMedals.busy())) { setTimeout(go, 3000); return; }
      if (read(localStorage, PARTY) === day) return;
      write(localStorage, PARTY, day); it.kit.party(id);
    }, 1800);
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
  var MINE = [34, 42, 39, 48, 44, 57, 50, 61, 55, 47, 38, 44, 33, 40, 52, 49, 63, 58, 70, 66, 79, 75, 88];
  function sample(w) {
    var n = MINE.length - 1, out = [], g = function (i) { return MINE[Math.max(0, Math.min(n, i))]; };
    for (var i = 0; i < n; i++) for (var k = 0; k < 14; k++) { var t = k / 14, a = g(i - 1), b = g(i), c = g(i + 1), d = g(i + 2); out.push({ x: 20 + (i + t) / n * (w - 44), y: 232 - (.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t * t * t) - 20) * 1.75 }); }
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
      var card = q('.mr-card'), pts = sample(card.clientWidth), kit = dress(card, function () { return pts; });
      q('path').setAttribute('d', 'M' + pts.map(function (p) { return p.x.toFixed(1) + ' ' + p.y.toFixed(1); }).join('L'));
      kit.set(set.reward); if (set.reward.party) setTimeout(function () { kit.party(set.reward.party); }, 500);
      function rows() {
        q('.mr-list').innerHTML = '';
        kinds.forEach(function (k) {
          var id = set.reward[k], on = wear[k] === id, row = document.createElement('div'); row.className = 'mr-row';
          var text = document.createElement('div'), b = document.createElement('b'), s = document.createElement('small');
          s.textContent = KINDS[k]; b.textContent = pack.names[id]; if (k === 'name') { b.className = 'lb-nm'; b.dataset.mdName = id; }
          text.append(s, b); row.append(text);
          if (k === 'party') row.append(button('再看一次', false, function () { kit.party(id); }));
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
        if (!set.done) write(sessionStorage, TRIAL, { until: Date.now() + 32000, wear: { bg: set.reward.bg, line: set.reward.line, party: set.reward.party } });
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

  function ready() { cards(); if (document.getElementById('hv2')) { sync(); } paint(); }
  window.StockBotRewards = { open: open, took: took };
  document.addEventListener('stockbot:pagecontentready', ready);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready, { once: true }); else ready();
})();
