/* 體檢頁「崩盤重播」：小人坐雪橇滑下當年的跌勢，看現在的持股每天剩多少、哪檔最傷。
 * 卡片放在體檢的 slot 裡；每檔市值由 risk-check.js 用 stockbot:risk-ready 傳進來，和上下兩張圖一致。 */
(function () {
  'use strict';
  const CSS = `
:host{display:block;--card:var(--st-surface);--ink:var(--st-ink);--sub:var(--st-ink-soft);--line:var(--st-sep,var(--st-line));--soft:color-mix(in srgb,var(--st-ink) 5%,transparent);--me:var(--st-accent);--mk:var(--st-ink-faint);--up:var(--st-up);--dn:var(--st-down);--hot:#C26A00;font:15px/1.55 var(--st-font);color:var(--ink);font-variant-numeric:tabular-nums;-webkit-tap-highlight-color:transparent}
:host([data-dark]){--hot:#E7A244}
*{box-sizing:border-box;min-width:0;margin:0}
section{background:var(--card);border-block:1px solid var(--line);padding:18px 16px;margin-top:10px}
h2{font-size:19px;line-height:1.35;font-weight:700}
button{font:inherit;color:inherit;border:0;background:none;padding:0;cursor:pointer;touch-action:manipulation}
button:focus-visible,canvas:focus-visible{outline:2px solid var(--me);outline-offset:2px;border-radius:12px}
.pick{display:flex;gap:6px;margin:12px 0 14px}.pick button{flex:1;min-height:44px;border-radius:12px;background:var(--soft);color:var(--sub);font-size:14px}.pick [aria-pressed=true]{background:var(--ink);color:var(--card);font-weight:700}
.lead{font-size:14px;color:var(--sub)}
.big{font-size:44px;line-height:1.15;font-weight:750;letter-spacing:-.02em;white-space:nowrap}.big small{font-size:17px;font-weight:400;letter-spacing:0;color:var(--sub);margin-left:6px}
.vs{display:flex;gap:16px;font-size:14px;color:var(--sub);margin-top:2px}.vs b{font-size:15px}.vs i{display:inline-block;width:14px;height:4px;border-radius:2px;background:var(--me);vertical-align:middle;margin-right:5px}.vs span+span i{background:var(--mk)}
.u{color:var(--up)}.d{color:var(--dn)}
canvas{display:block;width:100%;height:250px;margin-top:8px;touch-action:pan-y;cursor:ew-resize;user-select:none;-webkit-user-select:none}
.ctl{display:flex;gap:12px;align-items:center;min-height:52px;margin-top:6px}
.go{flex:none;width:48px;height:48px;border-radius:50%;background:var(--me);color:var(--st-on-accent,#fff);display:grid;place-items:center;transition:transform 120ms}.go:active{transform:scale(.94)}.go svg{width:20px;height:20px;fill:currentColor}
.cap{font-size:14px;line-height:1.45;color:var(--sub)}.cap b{display:block;color:var(--ink);font-size:15px}
.sum{display:grid;grid-template-rows:0fr;transition:grid-template-rows 280ms cubic-bezier(.22,.8,.26,1)}.sum.on{grid-template-rows:1fr}.sum p{overflow:hidden;font-size:15px}.sum p::before{content:'';display:block;height:10px}
h3{font-size:15px;margin-top:14px;padding-top:14px;border-top:1px solid var(--line)}
.rows{position:relative;margin-top:6px;overflow:hidden}
.row{position:absolute;inset:0 0 auto;height:52px;width:100%;display:block;text-align:left;transition:transform 280ms cubic-bezier(.22,.8,.26,1)}
.row .t{display:flex;align-items:baseline;gap:6px;font-size:15px;line-height:26px}.row .n{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.row em{flex:none;font-style:normal;font-size:11.5px;line-height:16px;padding:0 5px;border-radius:5px;background:var(--soft);color:var(--sub)}.row .v{margin-left:auto;flex:none;font-weight:700}.row .q{flex:none;width:52px;text-align:right;font-size:13.5px;color:var(--sub)}
.bar{display:flex;height:10px;margin-top:2px}.bar i{height:100%}.bar .k{background:var(--me);opacity:.55;border-radius:5px 0 0 5px}.bar .x{border-radius:0 5px 5px 0}
.row[aria-pressed=true] .n{color:var(--hot);font-weight:700}.row[aria-pressed=true] .k{background:var(--hot);opacity:1}
.more{display:block;width:100%;min-height:44px;color:var(--me);font-weight:700;font-size:14px}
.foot{font-size:12.5px;color:var(--sub);margin-top:10px}
.wait{color:var(--sub);font-size:14px;margin-top:8px}.wait button{color:var(--me);font-weight:700;min-height:44px}
@media(prefers-reduced-motion:reduce){.row,.go,.sum{transition:none}}
@media(max-width:699px){section{margin-inline:calc(50% - 50vw)}}
@media(min-width:700px){section{border:1px solid var(--line);border-radius:var(--st-radius,16px)}}`;
  const PLAY = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 2.6v14.8a1 1 0 0 0 1.5.9l12-7.4a1 1 0 0 0 0-1.8l-12-7.4A1 1 0 0 0 5 2.6z"/></svg>';
  const PAUSE = '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="4" y="2.5" width="4.5" height="15" rx="1.5"/><rect x="11.5" y="2.5" width="4.5" height="15" rx="1.5"/></svg>';
  const SHOW = 6, ROW = 52, H = 250, TOP = 34, BOT = 24;
  const flakes = Array.from({length: 34}, (_, i) => { const n = k => Math.abs(Math.sin(i * 12.9898 + k * 78.233) * 43758.5453) % 1; return {x: n(1), y: n(2), r: .7 + n(3) * 1.3, a: .5 + n(4) * .5, s: .008 + n(5) * .014}; });
  const calm = matchMedia('(prefers-reduced-motion:reduce)');
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const masked = () => window.__stockbotHomePrivacyMasked === true;
  const cash = x => masked() ? '******' : Math.round(Math.abs(x)).toLocaleString('en-US');
  const signed = x => masked() ? '******' : (Math.round(x) > 0 ? '+' : Math.round(x) < 0 ? '-' : '') + cash(x);
  const pct = r => { const v = (r - 1) * 100; return (v > .05 ? '+' : v < -.05 ? '-' : '') + Math.abs(v).toFixed(1) + '%'; };
  const day = d => `${+d.slice(0, 4)}/${+d.slice(5, 7)}/${+d.slice(8)}`;
  const ms = d => Date.UTC(+d.slice(0, 4), d.slice(5, 7) - 1, +d.slice(8));
  const span = (a, b) => { const n = (ms(b) - ms(a)) / 864e5; return n < 45 ? `${Math.round(n)} 天` : `${Math.round(n / 30.4)} 個月`; };
  const tone = r => r >= 1 ? 'u' : 'd', clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  /* 一段歷史套在現在的市值上：you 是每天的總市值 ÷ 今天 */
  function prepare(scene, data) {
    const value = Object.fromEntries(data.code.map((c, i) => [c, data.v[i]])), name = Object.fromEntries(data.code.map((c, i) => [c, data.n[i]]));
    const rows = scene.rows.filter(r => value[r.code] > 0).map(r => ({...r, v: value[r.code], n: name[r.code]}));
    const total = rows.reduce((a, r) => a + r.v, 0);
    if (!total) return null;
    const you = scene.d.map((_, i) => rows.reduce((a, r) => a + r.v * r.p[i], 0) / total / 1000), mkt = scene.m.map(v => v / 1000);
    const back = a => { const low = a.indexOf(Math.min(...a)); return [low, a.findIndex((v, i) => i > low && v >= 1)]; };
    const [low, home] = back(you), [, mhome] = back(mkt);
    /* 漲回原點就停；從沒跌過的看大盤漲回來為止 */
    const stop = low > 0 ? home : mhome, end = stop < 0 ? scene.d.length - 1 : Math.min(scene.d.length - 1, stop + 1);
    const t = scene.d.map(ms), at = i => (t[i] - t[0]) / (t[end] - t[0]);
    const notes = scene.notes.map(([d, text]) => ({d, text, i: scene.d.findIndex(x => x >= d)})).filter(n => n.i >= 0 && n.i <= end);
    return {...scene, rows, total, you, mkt, low, home, end, at, notes};
  }

  function mount(host, scenes, data) {
    const root = host.shadowRoot;
    root.innerHTML = `<style>${CSS}</style><section><h2>崩盤重播</h2><div class="pick">${scenes.map((s, i) => `<button type="button" data-s="${i}">${esc(s.title)}</button>`).join('')}</div>
<div class="lead" id="lead"></div><div class="big"><span id="loss"></span><small>元</small></div><div class="vs"><span><i></i>你 <b id="py"></b></span><span><i></i>大盤 <b id="pm"></b></span></div>
<canvas id="hill" tabindex="0" role="slider" aria-label="選一天" aria-valuemin="0"></canvas>
<div class="ctl"><button type="button" class="go" id="go"></button><div class="cap" id="cap"></div></div><div class="sum" id="said"><p id="sum"></p></div>
<h3 id="rh"></h3><div class="rows" id="rows"></div><button type="button" class="more" id="more"></button><p class="foot" id="foot"></p></section>`;
    const $ = i => root.getElementById(i), hill = $('hill'), g = hill.getContext('2d');
    let S, now = 0, reach = 0, W = 0, color = {}, picked = null, all = false, frame = 0, playing = false, rested = false, dust = [], order = '', els = [], jolt = 0, legs = 0;

    const paint = () => {
      host.toggleAttribute('data-dark', /^(night|neon)$/.test(document.documentElement.dataset.uiTheme || ''));
      const probe = document.createElement('i'); root.append(probe);
      for (const k of ['me', 'mk', 'up', 'dn', 'ink', 'sub', 'line', 'card', 'hot']) { probe.style.color = `var(--${k})`; color[k] = getComputedStyle(probe).color; }
      probe.style.color = 'color-mix(in srgb,var(--me) 45%,var(--card))'; color.soft = getComputedStyle(probe).color; color.font = getComputedStyle(host).fontFamily; color.snow = host.hasAttribute('data-dark') ? .55 : 1; probe.remove();
    };
    const mix = (a, i) => { const k = Math.min(Math.floor(i), a.length - 2), f = i - k; return a[k] + (a[k + 1] - a[k]) * f; };

    function geometry() {
      const you = S.you.slice(0, S.end + 1), own = picked && S.rows.find(r => r.code === picked);
      const seen = [...you, ...S.mkt.slice(0, S.end + 1), 1, ...(own ? own.p.slice(0, S.end + 1).map(v => v / 1000) : [])];
      const hi = Math.min(S.low > 0 ? 1.06 : 1.5, Math.max(...seen)), lo = Math.min(...seen), pad = (hi - lo) * .07 || .02;
      S.own = own ? own.p.map(v => v / 1000) : null;
      S.x = i => 10 + mix(S.pos, i) * (W - 20);
      S.y = v => TOP + (hi + pad - Math.min(v, hi)) / (hi - lo + 2 * pad) * (H - TOP - BOT);
    }
    /* 線到第 i 天（可以有小數）為止 */
    function trace(a, i) {
      g.beginPath(); g.moveTo(S.x(0), S.y(a[0]));
      for (let k = 1; k <= i; k++) g.lineTo(S.x(k), S.y(a[k]));
      if (i % 1) g.lineTo(S.x(i), S.y(mix(a, i)));
    }
    const area = (a, i, base) => { trace(a, i); g.lineTo(S.x(i), base); g.lineTo(S.x(0), base); g.closePath(); };

    function rider(x, y, angle, walking) {
      g.save(); g.translate(x, y - 1); g.scale(1.2, 1.2); g.lineCap = g.lineJoin = 'round';
      const sway = Math.sin(legs * 1.6) * 1.6, line = (w, c, ...p) => { g.lineWidth = w; g.strokeStyle = c; g.beginPath(); p.forEach(([a, b], i) => i ? g.lineTo(a, b) : g.moveTo(a, b)); g.stroke(); };
      if (walking) {  // 上坡：拉著雪橇走
        const s = Math.sin(legs) * 3.4;
        g.save(); g.rotate(angle); line(3, color.hot, [-25, -2], [-12, -2], [-10, -5]); g.restore();
        line(1, color.sub, [-10 * Math.cos(angle), -5 - 10 * Math.sin(angle)], [2, -10]);
        line(2.6, color.ink, [s, 0], [1, -7], [-s, 0]); line(4.4, color.ink, [1, -8], [2.5, -14]);
        g.fillStyle = color.ink; g.beginPath(); g.arc(4, -19, 3.8, 0, 7); g.fill();
        line(2.4, color.up, [0, -15.5], [-7, -15 + sway]);
      } else {
        g.rotate(angle); line(3, color.hot, [-10, -2], [9, -2], [12, -6]);
        line(2.6, color.ink, [-3, -5], [4, -6], [8, -4]); line(4.6, color.ink, [-4, -6], [-5, -12]); line(2.2, color.ink, [-4, -11], [5, -9]);
        g.fillStyle = color.ink; g.beginPath(); g.arc(-4.5, -17.5, 3.8, 0, 7); g.fill();
        line(2.4, color.up, [-5, -14], [-13, -15 + sway]);
      }
      g.restore();
    }

    function draw() {
      if (!W) return;
      const k = devicePixelRatio || 1;
      if (hill.width !== Math.round(W * k)) { hill.width = Math.round(W * k); hill.height = Math.round(H * k); }
      g.setTransform(k, 0, 0, k, 0, 0); g.clearRect(0, 0, W, H);
      const floor = H - BOT, far = Math.max(reach, now), y1 = S.y(1), v = mix(S.you, now), hx = S.x(now), hy = S.y(v);
      g.save(); if (jolt > 0) g.translate(Math.sin(jolt * 40) * jolt * 7, 0);
      g.lineJoin = 'round';
      /* 天色跟著跌幅變暗 */
      g.save(); g.beginPath(); g.roundRect(0, 0, W, floor, 16); g.clip();
      const sky = g.createLinearGradient(0, 0, 0, floor); sky.addColorStop(0, color.me); sky.addColorStop(1, color.card);
      g.fillStyle = sky; g.globalAlpha = clamp(.14 + (1 - v) * .5, .14, .4); g.fillRect(0, 0, W, floor);
      g.fillStyle = '#fff'; for (const f of flakes) { g.globalAlpha = f.a * color.snow; g.beginPath(); g.arc(f.x * W, (f.y + legs * f.s) % 1 * floor, f.r, 0, 7); g.fill(); }
      g.fillStyle = color.mk; g.globalAlpha = .22; area(S.mkt, far, floor + 4); g.fill();
      g.globalAlpha = .75; g.strokeStyle = color.mk; g.lineWidth = 1.4; trace(S.mkt, far); g.stroke();
      /* 少掉的那一塊：原本的高度到現在的線 */
      g.save(); g.beginPath(); g.rect(0, y1, W, H); g.clip();
      g.fillStyle = color.dn; g.globalAlpha = .2; area(S.you, now, y1); g.fill(); g.restore();
      const hillFill = g.createLinearGradient(0, TOP, 0, floor); hillFill.addColorStop(0, color.me); hillFill.addColorStop(1, color.soft);
      if (far > now) { g.fillStyle = color.me; g.globalAlpha = .16; area(S.you, far, floor + 4); g.fill(); g.globalAlpha = .75; g.strokeStyle = '#fff'; g.lineWidth = 2; trace(S.you, far); g.stroke(); }
      g.fillStyle = color.card; g.globalAlpha = .6; area(S.you, now, floor + 4); g.fill();
      g.fillStyle = hillFill; g.globalAlpha = .8; area(S.you, now, floor + 4); g.fill();
      /* 稜線上的積雪 */
      g.globalAlpha = 1; g.strokeStyle = color.me; g.lineWidth = 6; trace(S.you, now); g.stroke(); g.strokeStyle = '#fff'; g.lineWidth = 3.6; trace(S.you, now); g.stroke();
      if (S.own) { g.strokeStyle = color.hot; g.lineWidth = 2; trace(S.own, far); g.stroke(); }
      g.setLineDash([3, 4]); g.lineWidth = 1; g.strokeStyle = color.sub; g.globalAlpha = .7; g.beginPath(); g.moveTo(0, y1); g.lineTo(W, y1); g.stroke(); g.setLineDash([]);
      g.globalAlpha = 1; g.font = `11.5px ${color.font}`; g.fillStyle = color.sub; g.textAlign = 'right'; g.fillText(`現在 ${cash(S.total)}`, W - 10, y1 - 6); g.restore();
      /* 日期刻度 */
      g.textAlign = 'center'; g.font = `11.5px ${color.font}`; g.fillStyle = color.sub; let edge = 0;
      S.d.slice(0, S.end + 1).forEach((d, i) => {
        const jan = i && d.slice(0, 4) !== S.d[i - 1].slice(0, 4), month = !i || d.slice(5, 7) !== S.d[i - 1].slice(5, 7);
        if (!month) return;
        const text = !i || jan ? d.slice(0, 4) : `${+d.slice(5, 7)}月`, w = g.measureText(text).width, x = clamp(S.x(i), w / 2, W - w / 2);
        if (x - w / 2 < edge || (!jan && i && S.d[i].slice(5, 7) % S.step !== 1 % S.step)) return;
        g.fillText(text, x, H - 7); edge = x + w / 2 + 12;
      });
      for (const p of dust) { g.globalAlpha = p.a * .95; g.fillStyle = '#fff'; g.beginPath(); g.arc(p.x, p.y, p.r, 0, 7); g.fill(); }
      g.globalAlpha = 1;
      const a = Math.max(0, now - S.near), b = Math.min(S.end, now + S.near), dx = S.x(b) - S.x(a) || 1;
      const slope = clamp(Math.atan2(S.y(mix(S.you, b)) - S.y(mix(S.you, a)), dx), -.95, .95);
      g.strokeStyle = color.dn; g.lineWidth = 1.5; if (v < 1) { g.globalAlpha = .6; g.beginPath(); g.moveTo(hx, y1); g.lineTo(hx, hy); g.stroke(); g.globalAlpha = 1; }
      rider(clamp(hx, 18, W - 20), hy, slope, now > S.low + .5 && S.low > 0);
      /* 跟著小人的跌幅牌 */
      const text = pct(v); g.font = `700 13px ${color.font}`;
      const w = g.measureText(text).width + 14, bx = clamp(hx - w / 2, 6, W - w - 6), by = Math.max(4, hy - 58);
      g.fillStyle = v >= 1 ? color.up : color.dn; g.beginPath(); g.roundRect(bx, by, w, 22, 11); g.fill();
      g.fillStyle = color.card; g.textAlign = 'center'; g.fillText(text, bx + w / 2, by + 15.5);
      g.restore();
    }

    /* 每檔的長條：左邊是還剩的錢，右邊是少掉或多出來的 */
    function buildRows() {
      els = S.rows.map(r => {
        const e = document.createElement('button');
        e.type = 'button'; e.className = 'row'; e.dataset.code = r.code;
        e.innerHTML = `<span class="t"><span class="n">${esc(r.n)}</span>${r.how ? '<em>估</em>' : ''}<span class="v"></span><span class="q"></span></span><span class="bar"><i class="k"></i><i class="x"></i></span>`;
        return {r, e, v: e.querySelector('.v'), q: e.querySelector('.q'), k: e.querySelector('.k'), x: e.querySelector('.x')};
      });
      $('rows').replaceChildren(...els.map(o => o.e)); order = '';
      $('more').hidden = els.length <= SHOW;
    }
    function rows(settle) {
      const most = Math.max(...S.rows.map(r => r.v)) * 1.12;
      for (const o of els) {
        const r = mix(o.r.p, now) / 1000, diff = o.r.v * (r - 1), size = o.r.v / most * 100;
        o.diff = diff; o.v.textContent = signed(diff); o.v.className = 'v ' + tone(r); o.q.textContent = pct(r);
        o.k.style.width = Math.min(1, r) * size + '%'; o.x.style.width = Math.min(Math.abs(r - 1) * size, 100 - Math.min(1, r) * size) + '%';
        o.x.style.background = `var(${r >= 1 ? '--up' : '--dn'})`;
      }
      if (!settle && playing && performance.now() - (rows.last || 0) < 320) return;
      rows.last = performance.now();
      const list = els.slice().sort((a, b) => a.diff - b.diff), key = list.map(o => o.r.code).join() + all;
      if (key === order) return;
      order = key;
      const n = all ? list.length : Math.min(SHOW, list.length);
      list.forEach((o, i) => { o.e.style.transform = `translateY(${i * ROW}px)`; o.e.style.visibility = i < n ? '' : 'hidden'; });
      $('rows').style.height = n * ROW + 'px'; $('more').textContent = all ? '收起來' : `看全部 ${list.length} 檔`;
    }

    function words() {
      const i = Math.round(now), v = mix(S.you, now), m = mix(S.mkt, now), diff = (v - 1) * S.total, lowest = rested && i === S.low && S.low > 0;
      $('lead').textContent = (lowest ? `最慘那天（${day(S.d[i])}），你會` : `走到 ${day(S.d[i])}，你會`) + (diff > 0 ? '多' : '少');
      $('loss').textContent = cash(diff); $('loss').className = tone(v);
      $('py').textContent = pct(v); $('py').className = tone(v); $('pm').textContent = pct(m); $('pm').className = tone(m);
      const note = S.notes.filter(n => n.i <= i).at(-1), own = picked && S.rows.find(r => r.code === picked);
      if (own) {
        const p = own.p.slice(0, S.end + 1), k = p.indexOf(Math.min(...p));
        $('cap').innerHTML = `<b>${esc(own.n)}${own.how ? '（估）' : ''}</b>${p[k] < 1000 ? `最多跌 ${(100 - p[k] / 10).toFixed(1)}%，在 ${day(S.d[k])}` : '這段時間沒有跌'}`;
      } else if (rested) $('cap').innerHTML = '<b>拖動山坡看任何一天</b>點下面一檔看它自己的線';
      else $('cap').innerHTML = note ? `<b>${day(note.d)}</b>${esc(note.text)}` : '';
      hill.setAttribute('aria-valuenow', i); hill.setAttribute('aria-valuetext', `${day(S.d[i])}，${pct(v)}`);
      $('go').innerHTML = playing ? PAUSE : PLAY; $('go').setAttribute('aria-label', playing ? '暫停' : '播放');
    }
    const show = settle => { words(); rows(settle); draw(); if (rested) $('said').classList.add('on'); };

    function verdict() {
      const said = $('sum'); $('said').classList.remove('on');
      if (S.low <= 0) { said.textContent = '這些股票那時候沒有跌到比原本少。'; return; }
      const gap = (S.you[S.low] - Math.min(...S.mkt.slice(0, S.end + 1))) * 100, bad = S.rows.slice().sort((a, b) => a.v * (a.p[S.low] - 1000) - b.v * (b.p[S.low] - 1000))[0];
      const drop = (1 - S.you[S.low]) * 100;
      said.innerHTML = `${Math.abs(gap) < 1 ? '跟大盤跌得差不多' : `比大盤${gap < 0 ? '多' : '少'}跌 ${Math.abs(gap).toFixed(0)}%`}，最傷的是 <b>${esc(bad.n)}</b>。`
        + `跌了 ${span(S.d[0], S.d[S.low])}到底，` + (S.home < 0 ? `到 ${+S.d.at(-1).slice(0, 4)} 年 ${+S.d.at(-1).slice(5, 7)} 月底都還沒漲回來。` : `再 ${span(S.d[S.low], S.d[S.home])}漲回來。`)
        + (drop >= 1 ? `跌 ${drop.toFixed(0)}% 要再漲 ${(100 / S.you[S.low] - 100).toFixed(0)}% 才回得來。` : '');
    }

    /* 跌的那段放慢，漲回來的那段快轉 */
    const pace = u => S.low < 4 ? u * S.end : u < .64 ? u / .64 * S.low : S.low + (u - .64) / .36 * (S.end - S.low);
    const unpace = i => S.low < 4 ? i / S.end : i <= S.low ? i / S.low * .64 : .64 + (i - S.low) / (S.end - S.low || 1) * .36;
    function halt() { cancelAnimationFrame(frame); frame = 0; playing = false; dust = []; jolt = 0; }
    function rest() { halt(); reach = S.end; now = Math.max(0, S.low); rested = true; show(true); }
    function play() {
      halt(); rested = false;
      if (calm.matches) { rest(); return; }
      if (now >= S.end - .01 || $('go').dataset.fresh !== '0') now = 0;
      $('go').dataset.fresh = '0'; playing = true;
      const total = S.d.length > 150 ? 11000 : 8500;
      let u = unpace(now), last = performance.now(), day0 = Math.floor(now), hold = 0;
      const tick = t => {
        if (!host.isConnected) return;
        const dt = Math.min(50, Math.max(0, t - last)); last = t;
        if (hold > 0) hold -= dt; else u = Math.min(1, u + dt / total);
        const before = now; now = pace(u); reach = Math.max(reach, now); legs += dt * .012;
        const k = Math.floor(now);
        if (k > day0) {
          for (let i = day0 + 1; i <= k; i++) if (S.you[i] / S.you[i - 1] < .965 && i <= S.low) jolt = .5;
          if (before < S.low && now >= S.low && S.low > 3) { now = S.low; u = unpace(now); hold = 900; jolt = .6; }  // 到底停一下
          day0 = k;
        }
        jolt = Math.max(0, jolt - dt / 700);
        if (now <= S.low && hold <= 0 && dust.length < 40) dust.push({x: clamp(S.x(now), 14, W - 16) - 6, y: S.y(mix(S.you, now)) - 2, r: 1 + Math.random() * 2, a: 1, vx: -.02 - Math.random() * .05, vy: -.02 - Math.random() * (jolt ? .09 : .03)});
        dust = dust.filter(p => (p.a -= dt / 650) > 0); for (const p of dust) { p.x += p.vx * dt; p.y += p.vy * dt; p.vy += dt * .00012; }
        if (u >= 1) { back(); return; }
        show(); frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    }
    /* 播完倒帶回最慘那天，讓結果停在那裡 */
    function back() {
      if (S.low <= 0) { halt(); reach = S.end; rested = true; now = S.end; $('go').dataset.fresh = '1'; show(true); return; }
      const from = now = S.end, t0 = performance.now(); reach = S.end; dust = []; jolt = 0;
      const tick = t => {
        if (!host.isConnected) return;
        const u = clamp((t - t0 - 500) / 900, 0, 1); now = from + (S.low - from) * (u < .5 ? 2 * u * u : 1 - 2 * (1 - u) ** 2);
        if (u >= 1) { $('go').dataset.fresh = '1'; rest(); return; }
        show(); frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    }

    function pick(n, go) {
      halt(); S = scenes[n]; S.pos = S.d.map((_, i) => S.at(i)); S.near = S.d.length > 150 ? 6 : 2.5; S.step = S.at(S.end) && (ms(S.d[S.end]) - ms(S.d[0])) / 864e5 > 400 ? 3 : 1;
      now = 0; reach = 0; picked = null; rested = false; $('go').dataset.fresh = '1'; hill.setAttribute('aria-valuemax', S.end);
      root.querySelectorAll('[data-s]').forEach(e => e.setAttribute('aria-pressed', String(+e.dataset.s === n)));
      geometry(); buildRows(); verdict();
      $('rh').textContent = '哪一檔賠最多';
      const by = {}; S.rows.forEach(r => { if (r.how) (by[r.how] ||= []).push(r.n); });
      const guess = Object.entries(by).map(([how, names]) => `${names.map(esc).join('、')}用${/^[A-Za-z0-9]/.test(how) ? ' ' : ''}${esc(how)}`).join('；');
      $('foot').innerHTML = '用當時每天的真實漲跌，套在你現在的持股上，配息都算進去。' + (guess ? `<br>標「估」的那時候還沒上市或查不到股價，改用別的漲跌代替：${guess}。` : '');
      if (go) play(); else show(true);
    }

    root.addEventListener('click', e => {
      const s = e.target.closest('[data-s]'), row = e.target.closest('[data-code]');
      if (s) pick(+s.dataset.s, true);
      else if (e.target.closest('#go')) { if (playing) { halt(); show(true); } else play(); }
      else if (e.target.closest('#more')) { all = !all; rows(true); }
      else if (row) {
        picked = picked === row.dataset.code ? null : row.dataset.code;
        root.querySelectorAll('[data-code]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.code === picked)));
        geometry(); show(true);
      }
    });
    const seek = i => { halt(); reach = S.end; rested = false; $('go').dataset.fresh = '0'; now = clamp(i, 0, S.end); show(true); };
    const point = e => {
      const r = hill.getBoundingClientRect(), f = clamp((e.clientX - r.left - 10) / (W - 20), 0, 1);
      let i = 0; while (i < S.end && S.pos[i + 1] <= f) i++;
      seek(i < S.end && f - S.pos[i] > S.pos[i + 1] - f ? i + 1 : i);
    };
    let held = false;
    hill.addEventListener('pointerdown', e => { held = true; hill.setPointerCapture(e.pointerId); point(e); });
    hill.addEventListener('pointermove', e => { if (held) point(e); });
    for (const n of ['pointerup', 'pointercancel']) hill.addEventListener(n, () => { held = false; });
    hill.addEventListener('keydown', e => { const k = {ArrowLeft: -1, ArrowRight: 1, PageDown: 10, PageUp: -10}[e.key]; if (k) { e.preventDefault(); seek(Math.round(now) + k); } });

    paint(); pick(0, false);
    let waiting = true, hid = masked();
    const start = () => { if (waiting && W) { waiting = false; play(); } };
    const size = new ResizeObserver(() => { const w = hill.clientWidth; if (w && w !== W) { W = w; geometry(); show(true); } });
    size.observe(hill);
    const seen = new IntersectionObserver(es => { if (es.at(-1).isIntersecting) start(); else if (playing) { halt(); show(true); } }, {threshold: .6});
    seen.observe(hill);
    const look = new MutationObserver(() => { paint(); draw(); });
    look.observe(document.documentElement, {attributes: true, attributeFilter: ['data-ui-theme']});
    const hide = () => setTimeout(() => { if (masked() !== hid) { hid = masked(); show(true); } });
    document.addEventListener('click', hide, true);
    return () => { halt(); size.disconnect(); seen.disconnect(); look.disconnect(); document.removeEventListener('click', hide, true); };
  }

  function bind() {
    const host = document.querySelector('#portfolio-v2 [data-crash-replay]'), risk = host && host.closest('[data-risk-check]');
    if (!risk || host.crashBound) return;
    host.crashBound = true;
    const root = host.shadowRoot || host.attachShadow({mode: 'open'});
    let stop = null, near = null, data = null, busy = false;
    const note = html => { root.innerHTML = `<style>${CSS}</style><section><h2>崩盤重播</h2><div class="wait">${html}</div></section>`; };
    function load() {
      if (busy || stop) return;
      busy = true;
      let token = '';
      try { token = new URLSearchParams(location.search).get('t') || localStorage.getItem('stockbot_web_token') || ''; } catch (e) {}
      fetch('/web/api/positions/crash' + (token ? '?t=' + encodeURIComponent(token) : ''), {credentials: 'same-origin', cache: 'no-store'})
        .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(j => {
          busy = false;
          if (!host.isConnected) return;
          const scenes = (j.scenes || []).map(s => prepare(s, data)).filter(Boolean);
          if (scenes.length) stop = mount(host, scenes, data); else host.hidden = true;
        })
        .catch(() => { busy = false; if (host.isConnected) note('現在讀不到。<button type="button">再試一次</button>'); });
    }
    root.addEventListener('click', e => { if (e.target.closest('.wait button')) load(); });
    const ready = () => {
      if (stop || near) return;
      data = risk.riskData; note('正在讀當年的股價…');
      near = new IntersectionObserver(es => { if (es.at(-1).isIntersecting) { near.disconnect(); load(); } }, {rootMargin: '600px'});
      near.observe(host);
    };
    risk.addEventListener('stockbot:risk-ready', ready);
    if (risk.riskData) ready();
    document.addEventListener('stockbot:pageleaving', function leave() { if (stop) stop(); if (near) near.disconnect(); stop = null; document.removeEventListener('stockbot:pageleaving', leave); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind, {once: true}); else bind();
  document.addEventListener('stockbot:page-ready', bind);
  document.addEventListener('stockbot:pagecontentready', bind);
})();
