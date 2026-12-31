/* 成就勳章：點開看立體勳章 (可以用手指轉)、達標的解鎖動畫、收盤後第一次打開今日頁時自動跳出。 */
(function () {
  'use strict';
  if (window.StockBotMedals) return;
  var V = '3', OUT = 'cubic-bezier(.22,.8,.26,1)';
  var CHECK = 'stockbot-medals-check', COUNT = 'stockbot-medals-count';
  var still = matchMedia('(prefers-reduced-motion: reduce)'), stage = null, maps = {};
  var SPARK = { gold: ['#ffe9a8', '#ffc23d', '#fff'], silver: ['#fff', '#cfdcf0', '#8fb4e8'], rose: ['#ffd9c7', '#ff9c78', '#fff'], iris: ['#8ff0ff', '#ff9be8', '#fff2a8', '#b8a6ff'] };

  function read(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function write(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* 無痕模式：下次再問一次 */ } }
  function pic(id, kind) { return '/static/medals/' + id + (kind || '') + '.webp?v=' + V; }
  function load(id) {
    return maps[id] || (maps[id] = new Promise(function (ok, no) {
      var image = new Image();
      image.onload = function () { ok(image); };
      image.onerror = function () { delete maps[id]; no(new Error('map')); };
      image.src = pic(id, '-3d');
    }));
  }
  function engine() {
    if (window.StockBotMedalGL) return Promise.resolve();
    return new Promise(function (ok, no) {
      var s = document.createElement('script');
      s.src = '/static/medals-gl.js?v=' + V; s.onload = ok; s.onerror = no; document.head.appendChild(s);
    });
  }
  function style() {
    if (document.querySelector('link[href^="/static/medals.css"]')) return Promise.resolve();
    return new Promise(function (ok) {
      var l = document.createElement('link');
      l.rel = 'stylesheet'; l.href = '/static/medals.css?v=4'; l.onload = l.onerror = ok; document.head.appendChild(l);
    });
  }
  function hush(text, money) { return money && read('stockbot_home_value_masked_v1') === '1' ? text.replace(/[\d,]+(?= 元)/, '******') : text; }

  // 背面：刻上名稱和拿到的日期，轉過去看得到。
  function engrave(m) {
    var c = document.createElement('canvas'), x = c.getContext('2d');
    c.width = c.height = 512;
    x.fillStyle = '#999'; x.fillRect(0, 0, 512, 512);
    x.strokeStyle = '#eee'; x.lineWidth = 9; x.beginPath(); x.arc(256, 256, 176, 0, 7); x.stroke();
    x.strokeStyle = '#c4c4c4'; x.lineWidth = 4; x.beginPath(); x.arc(256, 256, 162, 0, 7); x.stroke();
    x.fillStyle = '#111'; x.textAlign = 'center'; x.textBaseline = 'middle';
    x.filter = 'blur(1px)';
    var size = Math.min(50, 270 / m.name.length);
    x.font = '700 ' + size + 'px "PingFang TC","Noto Sans TC",sans-serif'; x.fillText(m.name, 256, 226);
    x.fillRect(196, 262, 120, 4);
    x.font = '600 34px -apple-system,"Noto Sans TC",sans-serif'; x.fillText(m.got || '還沒拿到', 256, 300);
    return c;
  }

  function open(list, options) {
    options = options || {};
    if (stage || !list.length) return Promise.resolve([]);
    var box = document.createElement('dialog'), at = 0, shown = [];
    box.className = 'md-stage is-waiting';
    box.setAttribute('aria-label', '成就勳章');
    box.innerHTML = '<div class="md-light"></div><div class="md-rays"></div><canvas class="md-sparks"></canvas><canvas class="md-gl"></canvas>' +
      '<div class="md-words" aria-live="polite"><h2></h2><p></p><small></small></div>' +
      '<div class="md-foot-bar"><button type="button" class="md-next"></button><button type="button" class="md-more"></button></div><div class="md-flash"></div>';
    var q = function (s) { return box.querySelector(s); };
    var face = q('.md-gl'), sky = q('.md-sparks'), pen = sky.getContext('2d'), next = q('.md-next'), more = q('.md-more');
    stage = box;
    document.body.appendChild(box);
    box.showModal();
    var ratio = Math.min(2, devicePixelRatio || 1), room = face.getBoundingClientRect();
    face.width = face.height = Math.round(room.width * ratio);
    sky.width = innerWidth * ratio; sky.height = innerHeight * ratio;
    var cx = room.left + room.width / 2, cy = room.top + room.height / 2;
    var gl = null, bits = [], frame = 0, before = 0;
    // 轉角、轉速、手指；mode: rest 平常、charge 蓄力、burst 剛解鎖
    var s = { x: 0, y: 0, vx: 0, vy: 0, held: false, mode: 'rest', t0: 0, stone: false, flash: 0, from: 0 };

    function spark(n, power, colors) {
      for (var i = 0; i < n; i++) {
        var a = Math.random() * 6.283, v = power * (.35 + Math.random() * .9), flake = Math.random() < .45;
        bits.push({ x: cx, y: cy, vx: Math.cos(a) * v, vy: Math.sin(a) * v - power * .25, life: 1, die: flake ? .45 + Math.random() * .3 : .8 + Math.random() * .7,
          size: flake ? 3 + Math.random() * 5 : 1 + Math.random() * 2, flake: flake, spin: Math.random() * 6, turn: 4 + Math.random() * 10, c: colors[i % colors.length] });
      }
    }
    function inward(colors) {
      var a = Math.random() * 6.283, r = room.width * (.5 + Math.random() * .25);
      bits.push({ x: cx + Math.cos(a) * r, y: cy + Math.sin(a) * r, vx: -Math.cos(a) * r * 1.9, vy: -Math.sin(a) * r * 1.9, life: 1, die: 2, size: 1.6, pull: true, c: colors[Math.random() * colors.length | 0] });
    }
    function rain(dt) {
      pen.clearRect(0, 0, sky.width, sky.height);
      if (!bits.length) return;
      pen.save(); pen.scale(ratio, ratio);
      bits = bits.filter(function (b) {
        b.life -= dt * b.die;
        if (b.life <= 0) return false;
        if (!b.pull) { var drag = Math.pow(b.flake ? .12 : .06, dt); b.vx *= drag; b.vy = b.vy * drag + (b.flake ? 420 : 160) * dt; }
        b.x += b.vx * dt; b.y += b.vy * dt; b.spin += b.turn * dt;
        pen.globalAlpha = Math.min(1, b.life * 2) * (b.pull ? 1 - b.life * .5 : 1);
        pen.fillStyle = pen.strokeStyle = b.c;
        if (b.flake) {
          pen.save(); pen.translate(b.x, b.y); pen.rotate(b.spin); pen.scale(1, Math.cos(b.spin * 1.7));
          pen.fillRect(-b.size / 2, -b.size * .3, b.size, b.size * .6); pen.restore();
        } else {
          pen.lineWidth = b.size; pen.lineCap = 'round'; pen.beginPath(); pen.moveTo(b.x, b.y); pen.lineTo(b.x - b.vx * .035, b.y - b.vy * .035); pen.stroke();
        }
        return true;
      });
      pen.restore();
    }

    function tick(now) {
      frame = requestAnimationFrame(tick);
      var dt = Math.min(.04, (now - (before || now)) / 1000), t = (now - s.t0) / 1000, m = list[at];
      before = now;
      var scale = 1, x = s.x, y = s.y;
      if (s.mode === 'charge') {
        // 灰色的石頭勳章：光往中間收，越抖越厲害。
        var p = Math.min(1, t / 1.05);
        if (p < .85 && Math.random() < .75) inward(SPARK[m.metal]);
        scale = .74 + .06 * p - .07 * Math.pow(p, 6);
        x = Math.sin(now * .055) * .10 * p * p; y = Math.sin(now * .071) * .16 * p * p;
        s.flash = p * p * .35;
        if (p >= 1) burst(now);
      } else if (s.mode === 'burst') {
        var e = 1 - Math.pow(1 - Math.min(1, t / 1.9), 3.4), k = Math.min(1, t / .6);
        s.y = (1 - e) * -Math.PI * 6; s.x = Math.sin(e * Math.PI) * .22;
        x = s.x; y = s.y;
        scale = 1 + Math.sin(k * Math.PI) * .13 - (1 - k) * .2;
        s.flash = Math.max(0, 1 - t * 2.4);
        if (t > .75) box.classList.remove('is-waiting');
        if (e >= 1 || s.held) { s.mode = 'rest'; s.t0 = now; s.y = s.held ? s.y % (2 * Math.PI) : 0; }
      } else {
        if (!s.held) {
          // 放手後先照手的速度轉，再停到最近的一面。
          var home = Math.round((s.y + s.vy * .28) / Math.PI) * Math.PI;
          s.vy += ((home - s.y) * 26 - s.vy * 5.2) * dt; s.vx += (-s.x * 40 - s.vx * 8) * dt;
          s.y += s.vy * dt; s.x += s.vx * dt;
        }
        var calm = Math.min(1, t / 1.2);
        x = s.x + Math.sin(now * .0011) * .10 * calm; y = s.y + Math.sin(now * .00083) * .26 * calm;
        s.flash *= .9;
      }
      if (gl && !gl.lost()) gl.draw({ x: x, y: y, fit: .70, scale: scale, stone: s.stone, flash: s.flash });
      rain(dt);
    }

    function burst(now) {
      var m = list[at];
      s.stone = false; s.mode = 'burst'; s.t0 = now;
      bits = []; spark(innerWidth < 500 ? 120 : 170, 900, SPARK[m.metal]);
      q('.md-flash').animate([{ opacity: .9 }, { opacity: 0 }], { duration: 420, easing: OUT });
      q('.md-rays').animate([{ opacity: 0, transform: 'scale(.4) rotate(0deg)' }, { opacity: 1, transform: 'scale(1) rotate(16deg)', offset: .25 }, { opacity: 0, transform: 'scale(1.1) rotate(50deg)' }], { duration: 3200, easing: OUT });
      if (navigator.vibrate) try { navigator.vibrate([12, 40, 28]); } catch (e) { /* 不支援就不震 */ }
      reveal(m);
    }
    function reveal(m) {
      if (shown.indexOf(m) < 0) { shown.push(m); if (options.seen) options.seen(m); }
    }
    function words(m) {
      var got = m.got && (!m.fresh || options.unlock);
      box.style.setProperty('--c', m.got ? m.c1 : '#33404f');
      q('h2').textContent = m.name;
      q('p').textContent = got ? m.why : m.rule;
      var line = q('.md-words small'), bar = q('.md-bar');
      line.textContent = got ? m.got + ' 拿到' : hush(m.left, m.money);
      if (bar) bar.remove();
      if (!m.got && m.part > 0) { bar = document.createElement('i'); bar.className = 'md-bar'; bar.innerHTML = '<u style="--p:' + Number(m.part) + '"></u>'; line.after(bar); }
      var last = at === list.length - 1;
      next.textContent = !options.unlock ? '關閉' : last ? '收下' : '下一枚 (' + (at + 1) + '/' + list.length + ')';
      more.textContent = options.unlock ? (last ? (options.wall ? '' : '看全部勳章') : '全部收下') : m.got ? '再看一次解鎖' : '';
      more.hidden = !more.textContent;
    }
    function start(m, unlock) {
      box.classList.add('is-waiting');
      words(m);
      return Promise.all([engine(), load(m.id)]).then(function (all) {
        if (stage !== box) return;
        gl = gl || window.StockBotMedalGL.create(face);
        if (!gl) throw new Error('webgl');
        gl.set(all[1], m, engrave(m));
        s.x = s.y = s.vx = s.vy = 0; s.t0 = performance.now(); s.stone = !m.got || unlock; s.flash = 0;
        if (still.matches) {
          s.stone = !m.got; gl.draw({ x: -.1, y: .16, fit: .70, stone: s.stone }); reveal(m); box.classList.remove('is-waiting'); return;
        }
        s.mode = unlock ? 'charge' : 'rest';
        if (!unlock) { s.y = -1.9; s.vy = 5; requestAnimationFrame(function () { box.classList.remove('is-waiting'); }); }
        if (!frame) { before = 0; frame = requestAnimationFrame(tick); }
      }).catch(function () {
        // 沒有 WebGL 或圖抓不到：放靜態圖，內容照樣看得到。
        if (stage !== box) return;
        var image = q('.md-still') || document.createElement('img');
        image.className = 'md-still'; image.alt = ''; image.src = pic(m.id, m.got ? '' : '-off');
        face.hidden = true; face.after(image); reveal(m); box.classList.remove('is-waiting');
      });
    }

    var finish, done = new Promise(function (ok) { finish = ok; });
    function close(where) {
      if (stage !== box || box.dataset.closing) return;
      box.dataset.closing = '1';
      var end = function () {
        cancelAnimationFrame(frame); if (gl) gl.free();
        box.close(); box.remove(); stage = null; finish(shown);
        if (where) {
          var link = document.createElement('a');
          link.href = where; link.dataset.appNav = '1'; document.body.appendChild(link); link.click(); link.remove();
        }
      };
      if (still.matches) return end();
      box.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, easing: OUT, fill: 'forwards' });
      setTimeout(end, 200);
    }
    next.onclick = function () { if (options.unlock && at < list.length - 1) { at++; start(list[at], true); } else close(); };
    more.onclick = function () {
      if (!options.unlock) return start(list[at], true);
      if (at < list.length - 1) { list.slice(at + 1).forEach(reveal); close(); } else close('/web/medals');
    };
    box.addEventListener('cancel', function (e) { e.preventDefault(); close(); });
    // 手指轉勳章；點一下空白處也能關 (看圖時)。
    var last = null, moved = 0;
    box.addEventListener('pointerdown', function (e) {
      if (e.target.closest('button') || s.mode === 'charge') return;
      last = [e.clientX, e.clientY, e.timeStamp]; moved = 0; s.held = true; s.vx = s.vy = 0;
      box.setPointerCapture(e.pointerId);
    });
    box.addEventListener('pointermove', function (e) {
      if (!last) return;
      var dx = e.clientX - last[0], dy = e.clientY - last[1], dt = Math.max(1, e.timeStamp - last[2]) / 1000;
      moved += Math.abs(dx) + Math.abs(dy);
      s.y += dx * .011; s.x = Math.max(-.7, Math.min(.7, s.x + dy * .007));
      s.vy = s.vy * .6 + Math.max(-22, Math.min(22, dx * .011 / dt)) * .4;
      last = [e.clientX, e.clientY, e.timeStamp];
    });
    ['pointerup', 'pointercancel'].forEach(function (kind) {
      box.addEventListener(kind, function (e) {
        if (!last) return;
        if (e.timeStamp - last[2] > 90) s.vy = 0;
        last = null; s.held = false;
        if (kind === 'pointerup' && moved < 6 && !options.unlock && Math.hypot(e.clientX - cx, e.clientY - cy) > room.width * .42) close();
      });
    });
    if (!still.matches) box.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 280, easing: OUT });
    start(list[0], !!options.unlock);
    return done;
  }

  function saver(pack) {
    return function (m) {
      m.fresh = false;
      var form = new FormData();
      form.append('csrf_token', pack.csrf); form.append('ids', m.id);
      queue = queue.then(function () { return fetch('/web/api/medals/seen', { method: 'POST', body: form, credentials: 'same-origin', keepalive: true }); }).catch(function () { /* 沒存到：下次會再演一次 */ });
    };
  }
  var queue = Promise.resolve();
  // 打開勳章之後重數每一套；這一次剛集滿的回傳出來，馬上把獎勵拿給他看。
  function finish(pack) {
    var won = null;
    pack.sets.forEach(function (set) {
      set.have = pack.medals.filter(function (m) { return m.group === set.group && m.got && !m.fresh; }).length + (set.before || 0);
      if (!set.done && set.have >= set.total) { set.done = true; won = won || set; }
    });
    return won;
  }
  // 等「看過了」都存好再開，不然按「換上」時那邊還不知道已經集滿。
  function reward(pack, set) { return queue.then(function () { if (window.StockBotRewards) window.StockBotRewards.open(set, pack); }); }
  function remember(scope, got, total) { write(COUNT, scope + ':' + got + ':' + total); }

  function wall() {
    var page = document.getElementById('medal-wall');
    if (!page || page.dataset.ready) return;
    page.dataset.ready = '1';
    var pack = JSON.parse(page.querySelector('[data-md-data]').textContent), by = {}, save = saver(pack);
    pack.medals.forEach(function (m) { by[m.id] = m; });
    if (page.hasAttribute('data-md-pending')) catchUp(page, 0);
    function count() { return pack.medals.filter(function (m) { return m.got && !m.fresh; }).length; }
    remember(pack.scope, count(), pack.medals.length);
    function settle(list) {
      list.forEach(function (m) {
        var cell = page.querySelector('.md-cell[data-md="' + m.id + '"]');
        if (!cell || !cell.classList.contains('is-fresh')) return;
        cell.classList.remove('is-fresh'); cell.classList.add('is-lit');
        cell.querySelector('img').src = pic(m.id); cell.querySelector('small').textContent = m.got;
        if (!still.matches) cell.querySelector('.md-pic').animate([{ transform: 'scale(.7)' }, { transform: 'none' }], { duration: 420, easing: 'cubic-bezier(.2,1.2,.35,1)' });
      });
      pack.sets.forEach(function (set) {
        var group = page.querySelector('[data-set="' + set.group + '"]'), gift = group.querySelector('.md-gift');
        group.querySelector('h2 span').textContent = set.have + ' / ' + set.total;
        gift.classList.toggle('is-done', set.done);
        gift.querySelector('small').textContent = set.done ? '已經是你的了' : '集滿送，還差 ' + (set.total - set.have) + ' 枚';
        gift.querySelector('em').textContent = set.done ? '換上' : '看看';
      });
      page.querySelector('[data-md-count]').textContent = count();
      remember(pack.scope, count(), pack.medals.length);
      var left = pack.medals.filter(function (m) { return m.fresh; }).length, button = page.querySelector('[data-md-open-all]');
      if (button) { if (left) button.querySelector('b').textContent = left + ' 枚可以解鎖'; else button.remove(); }
    }
    page.addEventListener('click', function (e) {
      var gift = e.target.closest('[data-md-gift]');
      if (gift) { reward(pack, pack.sets.filter(function (set) { return set.group === gift.dataset.mdGift; })[0]); return; }
      var all = e.target.closest('[data-md-open-all]'), one = e.target.closest('[data-md]');
      if (!all && !one) return;
      var list = all ? pack.medals.filter(function (m) { return m.fresh; }) : [by[one.dataset.md]];
      open(list, { unlock: list[0] && list[0].fresh, wall: true, seen: function (m) { if (m.fresh) save(m); } }).then(function (list) {
        var won = finish(pack); settle(list);
        if (won) reward(pack, won).then(function () { document.dispatchEvent(new CustomEvent('stockbot:medalsets', { detail: pack.sets })); });
      });
    });
  }

  // 先看到的是上次的結果：等伺服器算好再換上。正在看勳章或有面板開著就等一下，不搶畫面。
  function catchUp(page, tries) {
    setTimeout(function () {
      if (!page.isConnected) return;
      if (document.hidden || stage || document.querySelector('dialog[open],[aria-modal="true"]:not([hidden])')) return catchUp(page, tries);
      var note = page.querySelector('[data-md-note]');
      if (tries >= 10) { if (note) note.textContent = '這是上次的結果，暫時沒辦法更新'; return; }
      fetch('/web/medals?fragment=1&ready=1', { credentials: 'same-origin', cache: 'no-store' }).then(function (r) {
        return r.ok && r.status !== 204 ? r.text() : '';
      }).then(function (html) {
        var next = html && new DOMParser().parseFromString(html, 'text/html').getElementById('medal-wall');
        if (!next || !page.isConnected || stage) return catchUp(page, tries + 1);
        next.classList.add('is-swapped');
        page.replaceWith(next);
        wall();
      }).catch(function () { catchUp(page, tries + 1); });
    }, tries ? 3000 : 2500);
  }

  function entry() {
    var link = document.querySelector('[data-md-scope]'), saved = (read(COUNT) || '').split(':');
    if (link && saved[0] === link.dataset.mdScope) link.querySelector('[data-md-entry]').textContent = '已拿到 ' + saved[1] + ' / ' + saved[2] + ' 枚';
  }

  // 收盤紀錄大約 14:10 存好；每天 14:30 後第一次停在今日頁時問一次就好。
  function session() {
    var t = new Date(Date.now() + (8 * 60 - 14.5 * 60) * 60000);
    return t.toISOString().slice(0, 10);
  }
  var waiting = 0;
  function nudge() {
    clearTimeout(waiting);
    if (location.pathname !== '/web/portfolio' || read(CHECK) === session()) return;
    waiting = setTimeout(function ask() {
      if (location.pathname !== '/web/portfolio') return;
      // 早報、回顧、導覽或別的面板開著就等它關掉，不搶畫面。
      if (busy()) { waiting = setTimeout(ask, 3000); return; }
      var day = session();
      fetch('/web/api/medals/new', { credentials: 'same-origin', headers: { Accept: 'application/json' } }).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      }).then(function (pack) {
        write(CHECK, day);
        remember(pack.scope, pack.got, pack.total);
        if (!pack.medals.length) return;
        pack.sets.forEach(function (set) { set.before = set.have; });
        // 先把動畫要用的東西抓好，跳出來就能直接演。
        return Promise.all([style(), engine(), load(pack.medals[0].id)]).then(function show() {
          if (location.pathname !== '/web/portfolio') return;
          if (busy()) { setTimeout(show, 3000); return; }
          var save = saver(pack);
          open(pack.medals, { unlock: true, seen: function (m) { save(m); pack.got++; remember(pack.scope, pack.got, pack.total); } }).then(function () { var won = finish(pack); if (won) reward(pack, won); });
        });
      }).catch(function () { /* 這次沒問到，下次進今日頁再問 */ });
    }, 2600);
  }
  function busy() { return !!stage || document.hidden || !document.getElementById('hv2') || !!document.querySelector('dialog[open],.sb-nq-float,[aria-modal="true"]:not([hidden])'); }

  function ready() { wall(); entry(); nudge(); }
  window.StockBotMedals = { open: open, busy: busy };
  document.addEventListener('stockbot:pagecontentready', ready);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready, { once: true }); else ready();
})();
