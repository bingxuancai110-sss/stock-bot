/* 創作者專屬主卡「創世」：只有管理員帳號拿得到 (medal_pages.py)。
   山谷是先算好的影片 (scripts/creator_look/bake.js)，走勢線、流星、天燈照當天真實資料即時畫。
   時間表 T0、T1、X0、X1 要和 bake.js 一致，光走到哪、山才會長到哪。 */
(function () {
  'use strict';
  if (window.StockBotCreator) return;
  var V = '1', DIR = '/static/creator/genesis-';
  var T0 = 1.25, T1 = 5.6, TB = T1 + .42, X0 = .067, X1 = .812, LIVE = 12.2, IDLE = 60000, TAU = Math.PI * 2;
  var still = matchMedia('(prefers-reduced-motion: reduce)');
  function clamp(v) { return Math.max(0, Math.min(1, v)); }
  function ease(v) { return 1 - Math.pow(1 - clamp(v), 3); }
  function io(v) { v = clamp(v); return v * v * (3 - 2 * v); }
  function rnd(i) { var v = Math.sin(i * 127.1 + 311.7) * 43758.5453; return v - Math.floor(v); }

  /* 光點先畫成小圖再貼，每一格不用重做漸層。 */
  var dots = {};
  function glow(x, px, py, r, rgb, a) {
    if (a <= .004 || r <= 0) return;
    var c = dots[rgb];
    if (!c) {
      c = dots[rgb] = document.createElement('canvas'); c.width = c.height = 96;
      var p = c.getContext('2d'), g = p.createRadialGradient(48, 48, 0, 48, 48, 48);
      g.addColorStop(0, 'rgba(' + rgb + ',1)'); g.addColorStop(.35, 'rgba(' + rgb + ',.35)'); g.addColorStop(1, 'rgba(' + rgb + ',0)');
      p.fillStyle = g; p.fillRect(0, 0, 96, 96);
    }
    var was = x.globalAlpha; x.globalAlpha = was * Math.min(1, a); x.drawImage(c, px - r, py - r, r * 2, r * 2); x.globalAlpha = was;
  }
  function ring(x, px, py, r, color, a, width) {
    if (a <= .01) return;
    x.globalAlpha = a; x.strokeStyle = color; x.lineWidth = width; x.beginPath(); x.arc(px, py, r, 0, TAU); x.stroke(); x.globalAlpha = 1;
  }
  function trace(x, L, from, to, dy) { x.beginPath(); for (var i = from; i <= to; i++) { if (i === from) x.moveTo(L[i].x, L[i].y + dy); else x.lineTo(L[i].x, L[i].y + dy); } }

  /* 影片整支抓下來再播：之後每次進今日頁都用手上這份，不會重複下載 (Safari 直接播網址會一直重抓)。 */
  var files = {};
  function file(name) {
    if (!files[name]) files[name] = fetch(DIR + name + '.mp4?v=' + V).then(function (r) { if (!r.ok) throw new Error(r.status); return r.blob(); })
      .then(function (b) { return URL.createObjectURL(b.type === 'video/mp4' ? b : new Blob([b], { type: 'video/mp4' })); }).catch(function (e) { files[name] = null; throw e; });
    return files[name];
  }

  function mount(card, line, opts) {
    var stage = document.createElement('div'), night = opts.intro && !still.matches, videos = {}, back, fx, tag, sheen = null;
    var mode = 'wait', tries = 0, tried = 0, t = 0, raf = 0, before = 0, drawn = 0, touched = performance.now(), born = touched, seen = true, dead = false, w = 0, h = 0;
    card.classList.add('mr-bg', 'cl-on');
    stage.className = 'cl-stage'; stage.setAttribute('aria-hidden', 'true');
    stage.innerHTML = '<img alt="" src="' + DIR + (night ? 'night' : 'day') + '.webp?v=' + V + '">';
    function canvas(name) { var c = document.createElement('canvas'); c.className = name; c.setAttribute('aria-hidden', 'true'); return c; }
    back = canvas('cl-back'); fx = canvas('cl-fx'); stage.append(back); card.prepend(stage);

    /* ---------- 小標 ---------- */
    tag = document.createElement('span'); tag.className = 'cl-tag'; tag.textContent = 'CREATOR'; card.append(tag);
    function place() {
      var box = card.getBoundingClientRect(), eye = card.querySelector('.hv2-eye svg:not([hidden])'), chip = card.querySelector('.duel-chip'), dates = card.querySelector('.duel-dates');
      var k = box.width / card.offsetWidth || 1, wide = tag.offsetWidth, tall = tag.offsetHeight, e = eye && eye.getBoundingClientRect(), c = chip && chip.getBoundingClientRect();
      if (e && !e.width) { e = card.querySelector('.hv2-eye').getBoundingClientRect(); e = { right: e.right - 12, top: e.top, height: e.height }; }
      // 平常放在眼睛右邊；右邊的「贏大盤」太長就改放在日期那一行中間。
      if (e && c && (c.left - e.right) / k >= wide + 14) { tag.style.left = (e.right - box.left) / k + 8 + 'px'; tag.style.top = (e.top + e.height / 2 - box.top) / k - tall / 2 + 'px'; }
      else if (dates) { var d = dates.getBoundingClientRect(); tag.style.left = (card.offsetWidth - wide) / 2 + 'px'; tag.style.top = (d.top + d.height / 2 - box.top) / k - tall / 2 + 'px'; }
      tag.classList.add('is-on');
    }

    if (still.matches) { place(); return { stop: stop, wake: place }; }
    card.classList.add('cl-line'); card.append(fx);

    /* ---------- 影片 ---------- */
    function video(name) {
      var v = document.createElement('video'); v.muted = v.defaultMuted = true; v.playsInline = true; v.setAttribute('muted', ''); v.setAttribute('playsinline', ''); v.setAttribute('disableremoteplayback', '');
      v.preload = 'auto'; stage.insertBefore(v, back);
      v.ready = file(name).then(function (src) { if (!dead && v.isConnected) v.src = src; });
      return v;
    }
    /* 回傳 false：這支手機現在不給自動播放 (省電模式)，或檔案抓不到。 */
    function play(v) { return v.ready.then(function () { if (!dead && v.src) return v.play(); }).then(function () { return true; }, function () { return false; }); }
    videos.loop = video('loop'); videos.loop.loop = true;
    videos.loop.addEventListener('playing', function () { videos.loop.classList.add('is-on'); });
    if (night) {
      videos.intro = video('intro');
      videos.intro.addEventListener('playing', function () { if (mode === 'wait') { mode = 'intro'; t = videos.intro.currentTime; videos.intro.classList.add('is-on'); wake(); } });
      videos.intro.addEventListener('ended', live);
      videos.intro.addEventListener('error', live);
      // 省電模式不給自動播放、或網路太慢：直接給日出的畫面，不讓人等。
      play(videos.intro).then(function (ok) { if (!ok && mode === 'wait' && !document.hidden) live(); });
      setTimeout(function () { if (mode === 'wait') live(); }, 4500);
    } else live();
    function live() {
      if (dead || mode === 'live') return;
      mode = 'live'; t = Math.max(t, LIVE); tag.classList.add('is-gold');
      stage.querySelector('img').src = DIR + 'day.webp?v=' + V;
      play(videos.loop).then(function () {
        // 循環段真的在播了才收掉開場那段，中間不會閃。
        setTimeout(function () { if (videos.intro) { free(videos.intro); videos.intro = null; } }, 180);
      });
      wake();
    }
    function free(v) { v.pause(); v.removeAttribute('src'); v.load(); v.remove(); }
    function roll(on) { var v = mode === 'live' ? videos.loop : videos.intro; if (!v) return; if (on) { if (v.paused && !v.ended) play(v); } else v.pause(); }

    /* ---------- 每一格 ---------- */
    var eyeOn = window.IntersectionObserver && new IntersectionObserver(function (e) { seen = e[e.length - 1].isIntersecting; if (seen) wake(); else roll(false); });
    if (eyeOn) eyeOn.observe(card);
    function wake() { if (dead) return; touched = performance.now(); if (!raf && card.isConnected) { before = 0; roll(true); raf = requestAnimationFrame(tick); } }
    function tick(now) {
      raf = 0;
      if (dead) return;
      if (!card.isConnected) { stop(); return; }
      if (document.hidden || !seen) { roll(false); return; }
      // 沒人動手機一分鐘就停在原地，省電；碰一下再動。
      if (mode === 'live' && now - touched > IDLE) { roll(false); return; }
      raf = requestAnimationFrame(tick);
      var dt = Math.min(.1, (now - (before || now)) / 1000); before = now;
      if (mode === 'wait') return;
      t += dt;
      if (mode === 'intro' && videos.intro) { var real = videos.intro.currentTime; if (Math.abs(real - t) > .09) t = real; }
      // 播放偶爾會被瀏覽器打斷 (剛好在換畫面)，隔一秒再試，最多五次。
      if (mode === 'live' && videos.loop.paused && tries < 5 && now - tried > 1000) { tried = now; tries++; play(videos.loop); }
      if (t > LIVE && now - drawn < 30) return; // 日出之後一秒 30 格就夠
      drawn = now; draw();
    }
    function draw() {
      var W = card.clientWidth, H = card.clientHeight;
      if (W !== w || H !== h) { w = W; h = H; [back, fx].forEach(function (c) { var k = c.k = Math.min(2, devicePixelRatio || 1); c.width = Math.round(W * k); c.height = Math.round(H * k); }); place(); }
      var b = pen(back), f = pen(fx), L = line();
      scenery(b, L, t, W, H);
      if (L && L.length > 1) path(f, L, t, W);
      gold();
    }
    function pen(c) { var x = c.getContext('2d'); x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, c.width, c.height); x.setTransform(c.k, 0, 0, c.k, 0, 0); x.globalAlpha = 1; x.lineJoin = x.lineCap = 'round'; return x; }
    /* 那一刻光走到第幾點：跟影片裡的山用同一條時間表，照左右位置找。 */
    function reach(L, time) {
      var p = clamp((time - T0) / (T1 - T0)), share = .45 * p + .55 * io(p), x = L[0].x + (L[L.length - 1].x - L[0].x) * share, i = 0;
      if (share >= 1) return L.length - 1;
      while (i < L.length - 1 && L[i].x < x) i++;
      return i;
    }

    /* 數字後面：灑下的光種子、光塵、天燈 */
    function scenery(x, L, t, W, H) {
      var i, a; x.globalCompositeOperation = 'lighter';
      if (L && t > T0 && t < T1 + 1.6) for (i = 0; i < 90; i++) {
        var at = T0 + (T1 - T0) * i / 90; a = (t - at) / (.8 + .7 * rnd(i + 5)); if (a < 0 || a > 1) continue;
        var s = L[reach(L, at)], sy = s.y + (H * .815 - s.y) * a * a, sx = s.x + (rnd(i + 9) - .5) * 46 * a + Math.sin(a * 7 + i) * 3;
        glow(x, sx, sy, 2 + 3.2 * rnd(i + 3), '255,214,130', (1 - a * .5) * .95);
        x.strokeStyle = 'rgba(255,220,150,' + .35 * (1 - a) + ')'; x.lineWidth = .8; x.beginPath(); x.moveTo(sx, sy); x.lineTo(sx, sy - 14 * a); x.stroke();
      }
      if (t > T1) for (i = 0; i < 30; i++) { a = (rnd(i) + t / 4.6) % 1; glow(x, rnd(i + 61) * W + Math.sin(a * 6 + i) * 9, H * .86 - a * H * .30, 1.2 + 2 * rnd(i + 3), '255,220,150', Math.sin(a * Math.PI) * .75 * clamp(t - T1)); }
      if (t > TB + .7) for (i = 0; i < 22; i++) {
        var begin = TB + .7 + rnd(i + 3) * 9, life = 13 + 5 * rnd(i + 6); if (t < begin) continue; a = ((t - begin) / life) % 1;
        var near = rnd(i + 11), size = 2.1 + near * near * 6.2, py = H * (.835 + .05 * near) - ease(a * .8) * H * (.50 + .42 * rnd(i + 31)) - a * 20, px = W * (.04 + .92 * rnd(i + 21)) + Math.sin(t * .7 + i * 2) * (5 + 6 * near) + a * 18 * (rnd(i + 41) - .4);
        var show = Math.min(1, a * 12, (1 - a) * 5) * (.62 + .38 * near);
        lamp(x, px, py, size, show, .85 + .15 * Math.sin(t * 7 + i * 4));
        var ry = H * .845 + (H * .845 - py) * .30;
        if (ry < H - 4) { x.save(); x.translate(px + Math.sin(t * 3 + i) * 1.6, ry); x.scale(.55, 1.7); glow(x, 0, 0, size * 2.4, '255,160,70', .34 * show); x.restore(); }
      }
      x.globalCompositeOperation = 'source-over';
    }
    function lamp(x, px, py, s, a, flick) {
      glow(x, px, py + s * .2, s * 4.2, '255,150,60', .55 * a * flick);
      x.globalCompositeOperation = 'source-over'; x.globalAlpha = a;
      var g = x.createLinearGradient(0, py - s * 1.25, 0, py + s * 1.1); g.addColorStop(0, '#d8622a'); g.addColorStop(.55, '#ffb052'); g.addColorStop(1, '#fff0c0');
      x.fillStyle = g; x.beginPath(); x.moveTo(px - s * .62, py + s); x.bezierCurveTo(px - s * 1.12, py - s * .3, px - s * .86, py - s * 1.25, px, py - s * 1.28); x.bezierCurveTo(px + s * .86, py - s * 1.25, px + s * 1.12, py - s * .3, px + s * .62, py + s); x.closePath(); x.fill();
      x.globalAlpha = 1; x.globalCompositeOperation = 'lighter';
    }

    /* 數字前面：流星、走勢線、終點的爆發、之後一直跑的光 */
    function path(x, L, t, W) {
      var N = L.length, o = L[0], end = L[N - 1], i, k, a, r;
      if (t < T0) return meteor(x, o, t, W);
      var at = reach(L, t), head = L[at];
      function across(stops) { var g = x.createLinearGradient(o.x, 0, end.x, 0); stops.forEach(function (c, n) { g.addColorStop(n / (stops.length - 1), c); }); return g; }
      function seg(width, color, alpha, dy) { x.globalAlpha = alpha; x.lineWidth = width; x.strokeStyle = color; trace(x, L, 0, Math.max(1, at), dy || 0); x.stroke(); }
      seg(5, '#140614', .35, 2.2); seg(13, '#ffaa50', .10); seg(7, '#ffbe64', .24);
      seg(3.6, across(['#e88a2c', '#ffc25e', '#ffe7b0']), 1); seg(1.3, across(['#ffe2ae', '#fff6dd', '#ffffff']), .95, -.7);
      x.globalAlpha = 1; x.globalCompositeOperation = 'lighter';
      k = t - T0; // 流星落地
      if (k < 1) {
        glow(x, o.x, o.y, 150 * (.5 + ease(k) * .5), '255,200,110', Math.pow(1 - k, 2) * .9);
        ring(x, o.x, o.y, 5 + ease(k) * 120, '#ffe2aa', Math.pow(1 - k, 2) * .7, 2 * (1 - k) + .3);
        for (i = 0; i < 40; i++) { a = rnd(i + 3) * TAU; r = ease(k) * (20 + rnd(i) * 90); glow(x, o.x + Math.cos(a) * r, o.y + Math.sin(a) * r + 34 * k * k, 1.2 + 2.6 * (1 - k), '255,220,150', 1 - k); }
      }
      if (t < T1 + .25) {
        k = t < T1 ? 1 : 1 - (t - T1) / .25; tail(x, L, at, 66, .8 * k, 1.5, 3.6);
        glow(x, head.x, head.y, 38, '255,190,95', .75 * k); glow(x, head.x, head.y, 11, '255,250,235', k);
        r = 26 + 5 * Math.sin(t * 23); x.fillStyle = 'rgba(255,246,220,' + .85 * k + ')'; x.fillRect(head.x - r, head.y - .4, r * 2, .8); x.fillRect(head.x - .4, head.y - r * .6, .8, r * 1.2);
        for (i = 0; i < 50; i++) { var q = t - rnd(i) * 1.2; if (q < T0) continue; a = (t - q) / 1.2; var p = L[reach(L, q)]; glow(x, p.x + (rnd(i + 9) - .5) * 34 * a, p.y + (rnd(i + 40) - .6) * 30 * a, 1.2 + 2.6 * (1 - a) * rnd(i + 2), '255,220,150', (1 - a) * k); }
      }
      if (t > T1 - .05 && t < TB) { // 屏息：光往終點收
        k = clamp((t - T1 + .05) / .45);
        for (i = 0; i < 44; i++) { a = rnd(i + 7) * TAU + k; r = (1 - k * k) * (40 + rnd(i + 2) * 110); glow(x, end.x + Math.cos(a) * r, end.y + Math.sin(a) * r, 1 + 2.4 * k, '255,222,150', k); }
        glow(x, end.x, end.y, 10 + 34 * k, '255,214,130', k);
      }
      if (t > TB && t < TB + 3) { // 爆發
        var tb = t - TB, f = Math.exp(-tb * 1.5);
        [0, .16, .36].forEach(function (late, n) { var v = (tb - late) / 1.7; if (v > 0 && v < 1) { ring(x, end.x, end.y, 6 + ease(v) * (420 - n * 90), '#ffe6b2', Math.pow(1 - v, 2) * (.5 - n * .12), 1.1); ring(x, end.x, end.y, Math.max(1, ease(v) * (420 - n * 90) - 6), '#ffd696', Math.pow(1 - v, 2) * (.10 - n * .02), 14 + 14 * v); } });
        glow(x, end.x, end.y, 230 * (.4 + .6 * ease(tb * 2)), '255,196,110', Math.exp(-tb * 3.2) * .85);
        for (i = 0; i < 90; i++) {
          k = tb / (1.1 + rnd(i) * 1.5); if (k > 1) continue; a = rnd(i + 7) * TAU; var far = 30 + rnd(i + 2) * 170, r1 = ease(k) * far, r0 = ease(Math.max(0, k - .05)) * far, fall = 38 * k * k;
          x.strokeStyle = 'rgba(255,220,150,' + (1 - k) * .6 + ')'; x.lineWidth = 1.1; x.beginPath(); x.moveTo(end.x + Math.cos(a) * r0, end.y + Math.sin(a) * r0 + fall); x.lineTo(end.x + Math.cos(a) * r1, end.y + Math.sin(a) * r1 + fall); x.stroke();
          glow(x, end.x + Math.cos(a) * r1, end.y + Math.sin(a) * r1 + fall, 1.2 + 3 * (1 - k) * rnd(i + 5), '255,222,150', 1 - k);
        }
        trace(x, L, 0, N - 1, 0); x.lineWidth = 16; x.strokeStyle = 'rgba(255,190,90,' + .22 * f + ')'; x.stroke(); x.lineWidth = 4.6; x.strokeStyle = 'rgba(255,248,225,' + .85 * f + ')'; x.stroke();
      }
      if (t > T1) {
        glow(x, end.x, end.y, 24, '255,196,100', .72 + .18 * Math.sin(t * 3.2));
        k = (t - TB - 1.6) / 2.1; // 光一直在線上跑
        if (k > 0) { k = (k % 1) * 1.3; i = Math.round(k * (N - 1)); tail(x, L, i, 84, .55, 1.2, 3); if (k < 1) { glow(x, L[i].x, L[i].y, 18, '255,205,115', .6); glow(x, L[i].x, L[i].y, 5, '255,255,255', .9); } }
        x.globalCompositeOperation = 'source-over'; x.fillStyle = '#fff8e6'; x.beginPath(); x.arc(end.x, end.y, 4.4, 0, TAU); x.fill();
      }
      x.globalCompositeOperation = 'source-over';
    }
    function tail(x, L, to, len, alpha, thin, fat) {
      for (var i = Math.max(1, to - len); i <= to && i < L.length; i++) { var a = 1 - (to - i) / len; x.strokeStyle = 'rgba(255,240,205,' + a * a * alpha + ')'; x.lineWidth = thin + fat * a; x.beginPath(); x.moveTo(L[i - 1].x, L[i - 1].y); x.lineTo(L[i].x, L[i].y); x.stroke(); }
    }
    function meteor(x, o, t, W) {
      var k = clamp((t - .12) / (T0 - .22)), e = k * k * (1.6 - .6 * k), sx = W * 1.06, sy = -24, i, q, a, A, B; if (k <= 0 || k >= 1) return;
      function at(v) { return { x: sx + (o.x - sx) * v, y: sy + (o.y - sy) * (v * .8 + v * v * .2) }; }
      x.globalCompositeOperation = 'lighter';
      for (i = 0; i < 50; i++) { q = e - i * .0075; if (q < 0) break; A = at(q); B = at(Math.max(0, q - .009)); a = 1 - i / 50; x.strokeStyle = 'rgba(255,' + (238 - i) + ',' + (205 - i * 2) + ',' + a * a * .8 + ')'; x.lineWidth = .4 + 4.2 * a * a; x.beginPath(); x.moveTo(A.x, A.y); x.lineTo(B.x, B.y); x.stroke(); }
      for (i = 0; i < 34; i++) { q = e - rnd(i) * .36; if (q < 0) continue; A = at(q); a = (e - q) / .36; glow(x, A.x + (rnd(i + 4) - .5) * 22 * a, A.y + (rnd(i + 8) - .2) * 24 * a, 1.4 + 2 * (1 - a), '255,214,140', (1 - a) * .9); }
      A = at(e); glow(x, A.x, A.y, 46, '255,196,110', .7); glow(x, A.x, A.y, 13, '255,255,245', 1); x.globalCompositeOperation = 'source-over';
    }

    /* 日出那一刻：金光掃過今天賺的數字，小標變金色 */
    function gold() {
      if (t > TB) tag.classList.add('is-gold');
      var k = (t - TB) / 1.25, money = card.querySelector('.duel-money');
      if (mode !== 'intro' || k <= 0 || k >= 1 || !money) { if (sheen) { sheen.remove(); sheen = null; } return; }
      var text = money.textContent.trim();
      if (!sheen) {
        // 按了眼睛隱藏金額、或數字還在翻滾，就不疊這一層。
        if (!/^[+\-−]?[\d,]+$/.test(text) || money.querySelector('.sb-odo')) { sheen = null; return; }
        var range = document.createRange(), box = card.getBoundingClientRect(), css = getComputedStyle(money); range.selectNodeContents(money); var q = range.getBoundingClientRect(), z = box.width / card.offsetWidth || 1;
        sheen = document.createElement('span'); sheen.className = 'cl-sheen'; sheen.setAttribute('aria-hidden', 'true'); sheen.textContent = text;
        ['fontFamily', 'fontSize', 'fontWeight', 'letterSpacing', 'fontVariantNumeric', 'fontFeatureSettings'].forEach(function (n) { sheen.style[n] = css[n]; });
        sheen.style.left = (q.left - box.left) / z - card.clientLeft + 'px'; sheen.style.top = (q.top - box.top) / z - card.clientTop + 'px'; sheen.style.lineHeight = q.height / z + 'px';
        card.append(sheen);
      }
      if (sheen.textContent !== text) { sheen.remove(); sheen = null; return; }
      sheen.style.setProperty('--x', -60 + k * (sheen.offsetWidth + 140) + 'px');
    }

    document.addEventListener('visibilitychange', wake); addEventListener('pointerdown', wake, { passive: true });
    requestAnimationFrame(function () { if (!dead) place(); }); wake();
    function stop() {
      if (dead) return; dead = true; cancelAnimationFrame(raf); raf = 0; if (eyeOn) eyeOn.disconnect();
      document.removeEventListener('visibilitychange', wake); removeEventListener('pointerdown', wake);
      Object.keys(videos).forEach(function (k) { if (videos[k]) free(videos[k]); });
      [stage, fx, tag, sheen].forEach(function (el) { if (el) el.remove(); });
      card.classList.remove('mr-bg', 'cl-on', 'cl-line');
    }
    return { stop: stop, wake: wake, now: function () { return { mode: mode, t: t }; } };
  }
  window.StockBotCreator = { mount: mount };
})();
