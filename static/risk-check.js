/* 持股頁「體檢」：大盤跌時少多少、錢集中在哪、誰跟誰一起動、誰最會晃、一年日曆。
 * 整塊畫在 shadow root 裡，不受頁面其他樣式影響，顏色跟著目前風格的 --st-* 走。
 * 金額用頁面上每檔現在的市值算；開了隱藏金額就遮起來。 */
(function () {
  'use strict';
  const CSS = `
:host{display:block;--bg:var(--st-page);--card:var(--st-surface);--ink:var(--st-ink);--sub:var(--st-ink-soft);--line:var(--st-sep,var(--st-line));--soft:color-mix(in srgb,var(--st-ink) 5%,transparent);--me:var(--st-accent);--mk:var(--st-ink-faint);--up:var(--st-up);--dn:var(--st-down);--hot:#C26A00;--wet:#fff;font:15px/1.55 var(--st-font);color:var(--ink);font-variant-numeric:tabular-nums;-webkit-tap-highlight-color:transparent}
:host([data-dark]){--hot:#E7A244;--wet:#0B1620}
*{box-sizing:border-box;min-width:0;margin:0}
section{background:var(--card);border-block:1px solid var(--line);padding:18px 16px;margin-top:10px}
section:first-child{margin-top:0}
h2{font-size:19px;line-height:1.35;font-weight:700}section>p{color:var(--sub);font-size:14px;margin:4px 0 14px}
svg,canvas{display:block;width:100%;touch-action:pan-y}text{font-size:11.5px;fill:var(--sub);font-family:var(--st-num-font)}
.lead{font-size:14px;color:var(--sub)}.lead b{color:var(--ink)}
.big{font-size:44px;line-height:1.15;font-weight:750;letter-spacing:-.02em;white-space:nowrap}.big small{font-size:17px;font-weight:400;letter-spacing:0;color:var(--sub);margin-left:6px}
#say{font-size:15px;color:var(--ink);margin:4px 0 8px;min-height:47px}
input{appearance:none;-webkit-appearance:none;width:100%;height:44px;background:none;display:block;margin:4px 0 0;padding:0;touch-action:pan-y}
input::-webkit-slider-runnable-track{height:6px;border-radius:3px;background:linear-gradient(90deg,var(--me) var(--p),color-mix(in srgb,var(--mk) 30%,transparent) var(--p))}
input::-moz-range-track{height:6px;border-radius:3px;background:linear-gradient(90deg,var(--me) var(--p),color-mix(in srgb,var(--mk) 30%,transparent) var(--p))}
input::-webkit-slider-thumb{-webkit-appearance:none;width:28px;height:28px;margin-top:-11px;border-radius:50%;background:var(--st-on-accent,#fff);border:7px solid var(--me);box-shadow:0 2px 8px rgba(15,35,55,.28)}
input::-moz-range-thumb{width:14px;height:14px;border-radius:50%;background:var(--st-on-accent,#fff);border:7px solid var(--me)}
input:focus-visible{outline:2px solid var(--me);border-radius:8px}
.ends{display:flex;justify-content:space-between;font-size:12.5px;color:var(--sub);margin-top:-6px}
.read{display:flex;justify-content:space-between;gap:12px;align-items:center;min-height:58px;margin-top:12px;padding-top:12px;border-top:1px solid var(--line);font-size:14px;color:var(--sub)}.read b{color:var(--ink);font-size:16px;display:block}.read>:last-child{text-align:right;flex:none}
.hit{cursor:pointer}.u{color:var(--up)!important}.d{color:var(--dn)!important}
.try{margin-top:12px;padding-top:14px;border-top:1px solid var(--line)}.try h3{font-size:15px}.try svg{margin-top:10px}.pick{display:flex;gap:6px;margin-top:12px}.pick button{flex:1;min-height:44px;border:0;border-radius:12px;background:var(--soft);color:var(--sub);font:inherit;font-size:14px;padding:0}.pick [aria-pressed=true]{background:var(--ink);color:var(--bg);font-weight:700}.read b.h{color:var(--hot)}.try .read{border:0;margin-top:4px;padding-top:6px}
.ind{margin-top:20px;padding-top:14px;border-top:1px solid var(--line)}.ind h3{font-size:15px;margin-bottom:8px}.bar{display:flex;gap:2px;height:22px}.bar i{border-radius:4px;background:var(--me)}.ind ul{list-style:none;padding:0;margin-top:9px;font-size:13px;color:var(--sub);display:flex;flex-wrap:wrap;gap:3px 14px}.ind li{display:flex;gap:5px;align-items:center}.ind li i{width:11px;height:11px;border-radius:3px;background:var(--me)}.ind li b{color:var(--ink)}
.scale{display:flex;align-items:center;gap:3px;font-size:12.5px;color:var(--sub);margin-top:10px}.scale i{width:15px;height:15px;border-radius:3px}.scale span{margin:0 5px}
footer{padding:12px 16px 8px;font-size:12.5px;color:var(--sub)}
.wait{min-height:220px;display:grid;place-content:center;justify-items:center;gap:12px;text-align:center;color:var(--sub)}
.wait button{font:inherit;font-weight:700;color:var(--st-on-accent,#fff);background:var(--me);border:0;border-radius:22px;min-height:44px;padding:0 22px}
@media(prefers-reduced-motion:no-preference){.sway .w1{animation:wv 4.2s linear infinite}.sway .w2{animation:wv 3.1s linear infinite reverse}@keyframes wv{to{transform:translateX(80px)}}.draw{stroke-dasharray:1;animation:dr 1.1s ease-out}@keyframes dr{from{stroke-dashoffset:1}}.rib{transition:opacity .25s,fill .25s}.wait i{width:26px;height:26px;border-radius:50%;border:3px solid var(--line);border-top-color:var(--me);animation:sp .8s linear infinite}@keyframes sp{to{transform:rotate(1turn)}}}
@media(max-width:699px){section,footer{margin-inline:calc(50% - 50vw)}}
@media(min-width:700px){section{border:1px solid var(--line);border-radius:var(--st-radius,16px)}}`;

  const HTML = `
<section>
<div class="lead">大盤如果跌 <b id="pc"></b>，你大約<span id="dir"></span></div>
<div class="big"><span id="loss"></span><small>元</small></div>
<p id="say"></p>
<svg id="hero" height="230" role="img" aria-label="過去一年市值與下跌情境"></svg>
<input id="drop" type="range" min="1" max="30" value="10" aria-label="大盤跌幅">
<div class="ends"><span>跌 1%</span><span>拖動改大盤跌幅</span><span>跌 30%</span></div>
</section>
<slot></slot>
<section>
<h2 id="th"></h2>
<p id="tp"></p>
<svg id="tree" height="300"></svg>
<div class="read" id="tr"></div>
<div class="try">
<h3 id="kh3"></h3>
<div class="lead" id="kl"></div>
<svg id="cmp" height="238"></svg>
<div class="pick" id="pick"><button type="button" data-k="0">不賣</button><button type="button" data-k="3">3 成</button><button type="button" data-k="5">一半</button><button type="button" data-k="10">全賣</button></div>
<div class="read" id="cmr"></div>
</div>
<div class="ind" id="ind"></div>
</section>
<section id="together">
<h2 id="ch"></h2>
<p id="cp">有線相連的，常在同一天一起漲跌，要跌會一起跌。線越深越像，點一檔看它連到誰。</p>
<svg id="ring" height="340"></svg>
<div class="read" id="rr"></div>
</section>
<section id="worth">
<h2 id="wh"></h2>
<p>越右邊，每天漲跌越大；越上面，一年漲越多。圓越大放越多錢，點一顆看細節。</p>
<svg id="bub" height="320"></svg>
<div class="read" id="br"></div>
<canvas id="strip" height="78"></canvas>
<div class="lead" style="text-align:center">每個點是過去一年的一天，看它當天漲跌多少</div>
</section>
<section id="year">
<h2 id="kh"></h2>
<p>如果一年前就抱著現在這些股票，每天會漲還是跌。一格是一天，點一格看當天。</p>
<svg id="cal"></svg>
<div class="scale" id="sc"></div>
<div class="read" id="cr"></div>
</section>
<footer id="ft"></footer>`;

  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const day = d => +d.slice(5, 7) + '/' + +d.slice(8);
  const tx = (x, y, s, o = '') => `<text x="${x}" y="${y}" ${o}>${s}</text>`;
  const calm = matchMedia('(prefers-reduced-motion:reduce)');
  const masked = () => window.__stockbotHomePrivacyMasked === true;
  const digits = x => Math.round(Math.abs(x)).toLocaleString('en-US');
  const cash = x => masked() ? '******' : digits(x);
  const signed = x => masked() ? '******' : (x > 0 ? '+' : x < 0 ? '-' : '') + digits(x);
  const wide = s => [...s].reduce((a, c) => a + (c.charCodeAt(0) > 255 ? 1 : .58), 0);
  const clip = (s, n) => { let out = ''; for (const c of s) { if (wide(out + c) > n) return out; out += c; } return out; };

  function mount(host, D) {
    const root = host.shadowRoot;
    root.innerHTML = `<style>${CSS}</style>${HTML}`;
    host.toggleAttribute('data-dark', /^(night|neon)$/.test(document.documentElement.dataset.uiTheme || ''));
    const $ = i => root.getElementById(i), N = D.n.length, all = [...Array(N).keys()], full = all.filter(i => D.r[i]);
    const T = D.v.reduce((a, b) => a + b), wt = D.v.map(v => v / T), beta = wt.reduce((a, w, i) => a + w * D.b[i], 0);
    /* 「佔你的錢」把現金算進分母（和持股清單一致）；大盤下跌的試算只算股票 */
    const share = D.v.map(v => v / (T + (D.money || 0)));
    const css = v => { const e = document.createElement('i'); e.style.color = `var(${v})`; root.append(e); const c = getComputedStyle(e).color; e.remove(); return c; };
    const move = i => -D.v[i] * Math.min(1, D.b[i] * p / 100), tone = v => v > 0 ? 'u' : 'd', hue = v => v > 0 ? '--up' : '--dn';
    /* 名字放不下時，ETF 改寫代號：截短的「元大台灣50」會認錯檔 */
    const label = (i, n) => wide(D.n[i]) <= n ? D.n[i] : D.code[i].startsWith('00') ? D.code[i] : clip(D.n[i], n);
    let p = 10, selT = 0, sold = 3, first = true;

    /* 一年走勢加下跌情境；hist 和 m 都以今天為 1 */
    const hist = D.hist.map(v => v * T), mkh = D.m.map(v => v * T), after = q => T + D.v.reduce((a, v, i) => a - v * Math.min(1, D.b[i] * q / 100), 0);
    const top = Math.max(T, after(30), ...hist, ...mkh), low = Math.min(after(30), T * .7, ...hist, ...mkh);
    function hero() {
      const s = $('hero'), W = s.clientWidth, H = 230, x1 = W * .7, x2 = W - 50, up = 24, bot = H - 26, lo = low - (top - low) * .04;
      const y = v => up + (top - v) / (top - lo) * (bot - up), x = i => i / Math.max(1, D.m.length - 1) * x1;
      const me = after(p), mk = T * (1 - p / 100), pts = a => a.map((v, i) => x(i).toFixed(1) + ' ' + y(v).toFixed(1)).join('L');
      const months = D.d.map((d, i) => [d, i]).filter(([d, i]) => i && d.slice(5, 7) !== D.d[i - 1].slice(5, 7) && +d.slice(5, 7) % 3 === 0);
      let ym = y(mk) + 4, yy = y(me) + 4;
      if (Math.abs(ym - yy) < 17) { const c = (ym + yy) / 2, k = yy >= ym ? 8.5 : -8.5; ym = c - k; yy = c + k; }
      const c = `var(${hue(me - T)})`, q = hist.length ? hist.indexOf(Math.max(...hist)) : -1;
      s.innerHTML = `<defs><linearGradient id="g" x1="0" x2="0" y1="0" y2="1"><stop stop-color="var(--me)" stop-opacity=".22"/><stop offset="1" stop-color="var(--me)" stop-opacity="0"/></linearGradient></defs>
<rect x="${x1}" y="${up - 8}" width="${x2 - x1}" height="${bot - up + 8}" fill="var(--soft)"/>${tx((x1 + x2) / 2, up + 7, '如果跌', 'text-anchor="middle"')}
${hist.length ? `<path d="M${x(0)} ${bot}L${pts(hist)}L${x1} ${bot}Z" fill="url(#g)"/>` : ''}
<path d="M0 ${y(me)}H${x2}" stroke="${c}" stroke-dasharray="2 4" opacity=".7"/>
<path d="M${pts(mkh)}" fill="none" stroke="var(--mk)" stroke-width="1.4" opacity=".75"/>
${hist.length ? `<path class="${first && !calm.matches ? 'draw' : ''}" pathLength="1" d="M${pts(hist)}" fill="none" stroke="var(--me)" stroke-width="2.2" stroke-linejoin="round"/>` : ''}
<path d="M${x1} ${y(T)}L${x2} ${y(mk)}L${x2} ${y(me)}Z" fill="${c}" opacity=".16"/>
<path d="M${x1} ${y(T)}L${x2} ${y(mk)}" stroke="var(--mk)" stroke-width="2"/><path d="M${x1} ${y(T)}L${x2} ${y(me)}" stroke="${c}" stroke-width="3"/>
<circle cx="${x1}" cy="${y(T)}" r="4.5" fill="var(--card)" stroke="var(--me)" stroke-width="2.5"/><circle cx="${x2}" cy="${y(mk)}" r="4" fill="var(--mk)"/><circle cx="${x2}" cy="${y(me)}" r="6" fill="${c}"/>
${tx(x2 + 9, ym, '大盤')}${tx(x2 + 9, yy, '你', 'style="font-size:14px;font-weight:700;fill:var(--ink)"')}
${months.map(([d, i]) => x(i) > 12 && x(i) < x1 - 34 ? tx(x(i), H - 7, +d.slice(5, 7) + '月', 'text-anchor="middle"') : '').join('')}${tx(x1, H - 7, '今天', 'text-anchor="middle" style="fill:var(--ink)"')}
${q >= 0 && q < hist.length - 5 ? `<circle cx="${x(q)}" cy="${y(hist[q])}" r="4" fill="var(--me)"/>` + tx(x(q) > x1 - 60 ? x(q) - 8 : x(q) + 8, y(hist[q]) - 5, '最高點', `text-anchor="${x(q) > x1 - 60 ? 'end' : 'start'}" style="fill:var(--ink)"`) : ''}`;
      first = false;
      $('pc').textContent = p + '%'; $('dir').textContent = me > T ? '多' : '少';
      $('loss').textContent = cash(me - T); $('loss').className = tone(me - T);
      const pct = Math.abs(me / T - 1) * 100;
      let text = `你的持股${me > T ? '漲' : '跌'} <b>${pct.toFixed(1)}%</b>，${me > T ? '變成' : '剩'} ${cash(me)} 元。`;
      if (hist.length && me < T) {
        let k = -1;
        for (let i = hist.length - 1; i >= 0; i--) if (hist[i] <= me) { k = i; break; }
        text += k < 0 ? '比過去一年任何一天都低。' : k > hist.length - 6 ? '這個價位最近幾天才出現過。' : `相當於退回 ${+D.d[k].slice(5, 7)} 月 ${+D.d[k].slice(8)} 日的水準。`;
        const gap = Math.round((1 - T / Math.max(...hist)) * 100);
        if (gap >= 1) text += `現在已比最高點低 ${gap}%。`;
      }
      $('say').innerHTML = text;
      $('drop').style.setProperty('--p', (p - 1) / 29 * 100 + '%');
    }

    /* 方塊圖 */
    const cells = [];
    function lay(it, x, y, w, h) {
      if (it.length < 2) { cells.push([it[0], x, y, w, h]); return; }
      const tot = it.reduce((a, i) => a + D.v[i], 0);
      let a = 0, k = 0;
      while (k < it.length - 1 && (k === 0 || a + D.v[it[k]] <= tot * .55)) a += D.v[it[k++]];
      const r = a / tot;
      if (w >= h * 1.05) { lay(it.slice(0, k), x, y, w * r, h); lay(it.slice(k), x + w * r, y, w * (1 - r), h); }
      else { lay(it.slice(0, k), x, y, w, h * r); lay(it.slice(k), x, y + h * r, w, h * (1 - r)); }
    }
    function tree() {
      const s = $('tree'), W = s.clientWidth, deep = Math.max(...wt);
      cells.length = 0; lay(all, 0, 0, W, 300);
      s.innerHTML = cells.map(([i, x, y, w, h]) => {
        const q = D.px[i], v = move(i), big = w > 80 && h > 95, size = w > 80 ? 15 : 12, room = w > 40 && h > 30, a = Math.max(0, w - 3), b = Math.max(0, h - 3);
        let line = '';
        if (q && big) {
          const mx = Math.max(...q), mn = Math.min(...q), sh = Math.min(46, h * .32);
          line = q.map((v, j) => (x + 2 + j / (q.length - 1) * (w - 4)).toFixed(1) + ' ' + (y + h - 8 - (v - mn) / (mx - mn || 1) * sh).toFixed(1)).join('L');
          line = `<path d="M${line}L${x + w - 2} ${y + h - 2}L${x + 2} ${y + h - 2}Z" fill="var(--me)" opacity=".12"/><path d="M${line}" fill="none" stroke="var(--me)" stroke-width="1.5" opacity=".7"/>`;
        }
        return `<g class="hit" data-i="${i}"><rect x="${x + 1.5}" y="${y + 1.5}" width="${a}" height="${b}" rx="${Math.min(7, a / 3, b / 3)}" fill="var(--me)" fill-opacity="${(.06 + wt[i] / deep * .22).toFixed(2)}" stroke="var(--me)" stroke-width="${i === selT ? 2 : 0}"/>${line}
${room ? tx(x + 9, y + 21, esc(label(i, (w - 14) / size)), `style="font-size:${size}px;font-weight:700;fill:var(--ink)"`) : ''}
${big ? tx(x + 9, y + 39, Math.round(share[i] * 100) + '%', 'style="font-size:13px"') + tx(x + 9, y + 58, signed(v), `style="font-size:14.5px;font-weight:700;fill:var(${hue(v)})"`) : room && h > 50 ? tx(x + 9, y + 38, wide(signed(v)) * 12 < w - 10 ? signed(v) : '', `style="font-size:12px;font-weight:600;fill:var(${hue(v)})"`) : ''}</g>`;
      }).join('');
      const i = selT, v = move(i), ups = all.filter(j => D.b[j] < 0).length;
      $('tp').textContent = `方塊越大，放的錢越多。${ups ? '紅綠' : '綠色'}數字是大盤跌 ${p}% 時，每檔大約${ups ? ups === N ? '多' : '多或少' : '少'}幾元。點一檔看細節。`;
      $('tr').innerHTML = `<span><b>${esc(D.n[i])}</b>${Math.abs(D.b[i]) < .05 ? '幾乎不跟著大盤動' : `大盤跌 1%，它平均${D.b[i] < 0 ? '漲' : '跌'} ${Math.abs(D.b[i]).toFixed(1)}%`}</span><span><b>${(share[i] * 100).toFixed(1)}%</b>佔你的錢</span>`;
    }
    /* 賣掉試算：一缸水是還會少的錢（反向的是會多的錢），橘色是跟不賣差的那一截，虛線是不賣的水位。
     * 第一次捲到時先裝滿到「不賣」再降下來；換一檔或換幾成也會動，拖大盤跌幅時直接跟著走。 */
    const still = calm.matches || !('IntersectionObserver' in window), PLAN = {0: '不賣', 3: '賣 3 成', 5: '賣一半', 10: '全賣'};
    let shown = null, waiting = !still, timer = 0;
    /* 只能賣整數股：幾成換算成最接近的股數 */
    const lots = k => Math.round(D.q[selT] * k / 10), part = k => D.q[selT] ? lots(k) / D.q[selT] : 0;
    const goal = () => { const now = T - after(p), left = k => now + move(selT) * part(k); return {now, v: left(sold), most: Math.max(Math.abs(now), Math.abs(left(10))) || 1}; };
    const wave = (w, y) => { let d = `M-160 ${y}`; for (let x = -160; x < w + 160; x += 80) d += `q20 -9 40 0t40 0`; return d + `V400H-160Z`; };
    function tank({now, v, most, filling}) {
      const s = $('cmp'), W = s.clientWidth, w = Math.min(W, 320), x0 = (W - w) / 2, bot = 238, full = bot - 30, mid = W / 2;
      const tall = n => Math.min(1, Math.abs(n) / most) * full, line = bot - tall(now), a = Math.min(tall(v), tall(now)), b = Math.max(tall(v), tall(now)), top = bot - a;
      const says = fill => tx(mid, bot - 74, (Math.abs(v) < .5 ? now : v) < 0 ? '會多' : '會少', `text-anchor="middle" style="font-size:15px;fill:${fill}"`) + tx(mid, bot - 36, cash(v), `text-anchor="middle" style="font-size:36px;font-weight:700;fill:${fill}"`);
      if (!s.firstChild || s.dataset.w !== String(W)) {
        s.dataset.w = W;
        s.innerHTML = `<defs><clipPath id="tk"><rect x="${x0}" y="0" width="${w}" height="${bot}" rx="26"/></clipPath><clipPath id="wl"><rect id="wr" x="0" width="${W}" height="400"/></clipPath></defs>
<g clip-path="url(#tk)"><rect x="${x0}" width="${w}" height="${bot}" fill="var(--soft)"/><rect id="gap" x="${x0}" width="${w}" fill="#F39A2D" fill-opacity=".38"/><g id="dry"></g><g id="sea"><g transform="translate(${x0} 0)"><path class="w1" d="${wave(w, 0)}" fill-opacity=".45"/><path class="w2" d="${wave(w, 3)}"/></g></g><g clip-path="url(#wl)"><g id="wet"></g></g></g><g id="mark"></g>`;
      }
      $('gap').setAttribute('y', bot - b); $('gap').setAttribute('height', filling ? 0 : Math.max(0, b - a + (a > 1 ? 12 : 0)));
      $('sea').setAttribute('transform', `translate(0 ${a > 1 ? top : 400})`); $('sea').setAttribute('fill', `var(${v < 0 ? '--up' : '--dn'})`);
      $('wr').setAttribute('y', a > 1 ? top + 3 : 400);
      $('dry').innerHTML = says('var(--ink)'); $('wet').innerHTML = says('var(--wet)');
      const word = differs(now, v), room = !filling && b - a > 34;
      $('mark').innerHTML = `<path d="M${x0} ${line}H${x0 + w}" stroke="var(--hot)" stroke-width="2" stroke-dasharray="5 4"/>` + tx(x0 + 18, line - 8, `不賣 ${cash(now)}`, 'style="font-size:12.5px;fill:var(--ink)"')
        + (room ? tx(mid, Math.min(bot - (a + b) / 2, bot - 125) + 6, `${word} ${cash(now - v)}`, 'text-anchor="middle" style="font-size:16px;font-weight:700;fill:var(--ink)"') : '');
      shown = {now, v, most};
    }
    const differs = (now, v) => now < 0 ? (now - v < 0 ? '少賺' : '多賺') : now - v < 0 ? '多賠' : '少賠';
    function run(...steps) {
      cancelAnimationFrame(timer);
      if (still) { tank(goal()); return; }
      let n = 0, from = shown, t0 = performance.now();
      const tick = t => {
        if (!host.isConnected) return;
        const [to, ms] = steps[n], u = Math.min(1, Math.max(0, t - t0) / ms), e = 1 - (1 - u) ** 3, mix = k => from[k] + (to[k] - from[k]) * e;
        tank({now: mix('now'), v: mix('v'), most: mix('most'), filling: to.filling});
        if (u === 1) { n++; from = to; t0 = t; }
        if (n < steps.length) timer = requestAnimationFrame(tick);
      };
      timer = requestAnimationFrame(tick);
    }
    function trial(go) {
      const end = goal(), {now, v} = end;
      $('kh3').textContent = `試算：如果賣掉一些${D.n[selT]}`;
      $('kl').textContent = `大盤跌 ${p}% 時，你全部持股會${now < 0 ? '多' : '少'}幾元`;
      root.querySelectorAll('[data-k]').forEach(e => e.setAttribute('aria-pressed', String(+e.dataset.k === sold)));
      $('cmr').innerHTML = sold ? `<span><b>${PLAN[sold]}（${lots(sold).toLocaleString()} 股）</b>拿回 ${cash(D.v[selT] * part(sold))} 元</span><span><b class="h">${differs(now, v)} ${cash(now - v)} 元</b>跟不賣比</span>` : '<span><b>不賣</b>維持現在這樣</span>';
      if (waiting) tank({now, v: 0, most: end.most, filling: true});
      else if (go) run([end, 700]);
      else { cancelAnimationFrame(timer); tank(end); }
    }
    {
      const g = {};
      D.g.forEach((k, i) => { g[k] = (g[k] || 0) + share[i]; });
      let a = Object.entries(g).sort((x, y) => y[1] - x[1]);
      if (a.length > 6) a = [...a.slice(0, 5), ['其他', a.slice(5).reduce((x, y) => x + y[1], 0)]];
      const op = [1, .68, .46, .3, .2, .13];
      $('ind').innerHTML = `<h3>你的錢有 ${Math.round(a[0][1] * 100)}% 在${esc(a[0][0])}</h3><div class="bar">${a.map((x, i) => `<i style="flex:${x[1]} 0 0;opacity:${op[i]}"></i>`).join('')}</div><ul>${a.map((x, i) => `<li><i style="opacity:${op[i]}"></i>${esc(x[0])} <b>${Math.round(x[1] * 100)}%</b></li>`).join('')}</ul>`;
    }

    /* 同步環：最多放市值最大的 12 檔；相近的排在一起 */
    const cast = full.slice(0, 12), LINK = 60, order = [];
    if (cast.length > 2) {
      const left = cast.slice(); order.push(left.shift());
      while (left.length) { const e = order.at(-1); left.sort((a, b) => D.c[e][b] - D.c[e][a]); order.push(left.shift()); }
    }
    const avg = i => cast.reduce((a, j) => a + (j === i ? 0 : D.c[i][j]), 0) / (cast.length - 1);
    const links = []; order.forEach(i => order.forEach(j => { if (j < i && D.c[i][j] >= LINK) links.push([i, j, D.c[i][j]]); }));
    const lead = links.length ? cast.reduce((a, i) => avg(i) > avg(a) ? i : a) : cast[0];
    let selR = lead;
    function ring() {
      const s = $('ring'), W = s.clientWidth, H = 340, cx = W / 2, cy = H / 2, R = Math.min(W / 2 - 58, 132), r = R - 13, gap = .035, M = order.length;
      const pt = (a, q) => [cx + q * Math.sin(a), cy - q * Math.cos(a)], f = a => a.map(v => v.toFixed(1)).join(' ');
      const sum = order.reduce((a, i) => a + D.v[i], 0), A = {}, slot = {};
      let a = 0;
      order.forEach(i => { const e = a + (.045 + D.v[i] / sum * (1 - .045 * M)) * 2 * Math.PI; A[i] = [a + gap / 2, e - gap / 2]; a = e; });
      const pos = i => order.indexOf(i);
      for (const i of order) {
        const far = k => (pos(k[0] === i ? k[1] : k[0]) - pos(i) + M) % M, l = links.filter(k => k[0] === i || k[1] === i).sort((x, y) => far(y) - far(x));
        const tot = l.reduce((q, k) => q + (k[2] - LINK + 8), 0), len = A[i][1] - A[i][0];
        let b = A[i][0];
        l.forEach(k => { const z = len * (k[2] - LINK + 8) / tot, m = Math.min(z * .86, .13); (slot[k[0] + '_' + k[1]] ||= {})[i] = [b + z / 2 - m / 2, b + z / 2 + m / 2]; b += z; });
      }
      const rib = ([i, j, c]) => {
        const o = slot[i + '_' + j], [p1, p2] = o[i], [q1, q2] = o[j], on = i === selR || j === selR, q = r - 4, arc = b => `A${q} ${q} 0 0 1 ${f(pt(b, q))}`;
        return [on, `<path class="rib" d="M${f(pt(p1, q))}${arc(p2)}Q${cx} ${cy} ${f(pt(q1, q))}${arc(q2)}Q${cx} ${cy} ${f(pt(p1, q))}Z" fill="var(${on ? '--hot' : '--me'})" opacity="${on ? Math.min(.9, .25 + (c - LINK) / 23 * .6) : .13}"/>`];
      };
      const seg = i => {
        const [b, e] = A[i], big = e - b > Math.PI ? 1 : 0, m = (b + e) / 2, l = pt(m, R + 10), sn = Math.sin(m), on = i === selR, end = sn > .25 ? 'start' : sn < -.25 ? 'end' : 'middle';
        const room = end === 'start' ? W - l[0] : end === 'end' ? l[0] : 80;
        const band = (o, n, fill) => `<path d="M${f(pt(b, o))}A${o} ${o} 0 ${big} 1 ${f(pt(e, o))}L${f(pt(e, n))}A${n} ${n} 0 ${big} 0 ${f(pt(b, n))}Z" fill="${fill}"/>`;
        return `<g class="hit" data-i="${i}">${band(R + 22, r - 22, 'transparent')}${band(R, r, `var(${on ? '--hot' : '--me'})`)}${tx(l[0].toFixed(1), (l[1] + 4).toFixed(1), esc(label(i, Math.max(2, room / 12.5))), `text-anchor="${end}" style="font-size:12.5px;fill:var(--ink);font-weight:${on ? 700 : 400}"`)}</g>`;
      };
      s.innerHTML = links.map(rib).sort((x, y) => x[0] - y[0]).map(x => x[1]).join('') + order.map(seg).join('');
      const mate = links.filter(k => k[0] === selR || k[1] === selR).map(k => [k[0] === selR ? k[1] : k[0], k[2]]).sort((x, y) => y[1] - x[1]);
      $('rr').innerHTML = mate.length ? `<span><b>${esc(D.n[selR])}</b>跟 ${mate.length} 檔常一起漲跌</span><span><b>${esc(D.n[mate[0][0]])}</b>跟它最像，${mate[0][1]} 分（滿分 100）</span>` : `<span><b>${esc(D.n[selR])}</b>跟其他檔都不太會一起漲跌</span>`;
    }

    /* 晃動對報酬 */
    const calmest = full.slice().sort((a, b) => D.sd[b] - D.sd[a]), rad = i => 6 + Math.sqrt(wt[i]) * 46;
    let selB = calmest[0];
    function bub() {
      const s = $('bub'), W = s.clientWidth, H = 320, sds = full.map(i => D.sd[i]), yrs = full.map(i => D.yr[i]);
      const lo = Math.max(0, Math.min(...sds) - .45), hi = Math.max(...sds) + .45, y0 = Math.min(0, ...yrs), y1 = Math.max(10, ...yrs), fat = Math.max(...full.map(rad)), pad = (y1 - y0) * Math.max(.14, fat / (254 - 2 * fat)), L = 50;
      const x = v => L + (v - lo) / (hi - lo) * (W - L - 8), y = v => 14 + (y1 + pad - v) / (y1 - y0 + 2 * pad) * (H - 66);
      const step = [5, 10, 25, 50, 100, 200, 500, 1000, 2000].find(k => (y1 - y0) / k <= 5) || 5000, grid = [];
      for (let v = Math.ceil((y0 - pad) / step) * step; v <= y1 + pad; v += step) grid.push(v);
      const xs = hi - lo > 5 ? 2 : hi - lo > 2 ? 1 : .5, ticks = [];
      for (let v = Math.ceil(lo / xs) * xs; v < hi; v += xs) ticks.push(v);
      const big = full.slice().sort((a, b) => D.v[b] - D.v[a]), done = [];
      const labels = big.map(i => {
        const r = rad(i), cx = x(D.sd[i]), cy = y(D.yr[i]), name = label(i, 5), w = wide(name) * 12.5;
        const over = (a, b, c, d) => full.some(j => { if (j === i) return false; const R = rad(j), dx = Math.max(a - x(D.sd[j]), 0, x(D.sd[j]) - c), dy = Math.max(b - y(D.yr[j]), 0, y(D.yr[j]) - d); return dx * dx + dy * dy < R * R * .8; });
        const free = o => o[2] && o[0] >= L && o[0] + w <= W && !done.some(q => o[0] < q[0] + q[2] && o[0] + w > q[0] && Math.abs(o[1] - q[1]) < 14);
        const spots = [[cx - w / 2, cy + 4.5, r * 2 > w + 4], [cx + r + 4, cy + 4.5, 1], [cx - r - 4 - w, cy + 4.5, 1], [cx - w / 2, cy - r - 5, 1], [cx - w / 2, cy + r + 14, 1]];
        const o = spots.find(o => free(o) && !over(o[0], o[1] - 11, o[0] + w, o[1] + 2)) || (i === selB ? spots.find(free) : null);
        if (!o) return '';
        done.push([o[0], o[1], w]);
        return tx(o[0], o[1], esc(name), 'style="font-size:12.5px;font-weight:600;fill:var(--ink);pointer-events:none"');
      }).join('');
      s.innerHTML = grid.map(v => `<path d="M${L} ${y(v)}H${W}" stroke="var(${v ? '--line' : '--mk'})"/>` + tx(L - 6, y(v) + 4, (v > 0 ? '+' : '') + v + '%', 'text-anchor="end"')).join('')
        + ticks.map(v => tx(x(v), H - 26, `${v}%`, 'text-anchor="middle"')).join('')
        + tx(0, 11, '一年漲跌') + tx(W, H - 6, '平常一天漲跌多少 →', 'text-anchor="end"')
        + big.map(i => { const on = i === selB, at = `cx="${x(D.sd[i])}" cy="${y(D.yr[i])}"`; return `<g class="hit" data-i="${i}"><circle ${at} r="${Math.max(rad(i), 18)}" fill="transparent"/><circle ${at} r="${rad(i)}" fill="var(${on ? '--hot' : '--me'})" fill-opacity="${on ? .85 : .42}"/></g>`; }).join('') + labels;
      const i = selB, v = D.yr[i];
      $('br').innerHTML = `<span><b>${esc(D.n[i])}</b>平常一天漲跌約 ${D.sd[i].toFixed(1)}%</span><span><b class="${v >= 0 ? 'u' : 'd'}">${v > 0 ? '+' : ''}${v.toFixed(0)}%</b>過去一年</span>`;
    }
    const jit = j => (Math.sin(12.9898 + j * 78.233) * 43758.5453) % 1;
    function strip(t = 1) {
      const c = $('strip'), W = c.clientWidth, H = 78, k = devicePixelRatio || 1, row = D.r[selB];
      if (!W) return;
      c.width = W * k; c.height = H * k; c.style.height = H + 'px';
      const g = c.getContext('2d'), mid = W / 2, half = W / 2 - 22, up = css('--up'), dn = css('--dn'), sub = css('--sub'), ln = css('--line');
      g.scale(k, k); g.font = '11.5px ' + getComputedStyle(host).fontFamily; g.textAlign = 'center'; g.strokeStyle = ln;
      for (const v of [-10, -5, 0, 5, 10]) { const X = mid + v / 11 * half; g.beginPath(); g.moveTo(X, 2); g.lineTo(X, 56); g.stroke(); g.fillStyle = sub; g.fillText(v ? (v > 0 ? '+' : '') + v + '%' : '0', X, 73); }
      row.forEach((v, j) => { g.fillStyle = v >= 0 ? up : dn; g.globalAlpha = .25 + Math.min(1, Math.abs(v) / 9) * .5; g.beginPath(); g.arc(mid + Math.max(-11, Math.min(11, v)) * t / 11 * half, 29 + jit(j) * 20, 2.8, 0, 7); g.fill(); });
    }

    /* 日曆 */
    const ret = D.hist.slice(1).map((v, i) => [D.d[i + 1], (v / D.hist[i] - 1) * 100, i + 1 < D.m.length - D.late ? (D.m[i + 1] / D.m[i] - 1) * 100 : null]);
    const worst = ret.length ? ret.reduce((a, b) => b[1] < a[1] ? b : a) : null;
    let selC = worst && worst[0];
    const shade = v => `color-mix(in srgb,var(${v >= 0 ? '--up' : '--dn'}) ${Math.round(12 + Math.min(1, Math.abs(v) / 8) * 88)}%,var(--soft))`;
    function cal() {
      const s = $('cal'), W = s.clientWidth, ut = d => Date.UTC(+d.slice(0, 4), d.slice(5, 7) - 1, +d.slice(8)), wk = d => Math.floor((ut(d) / 864e5 + 3) / 7), w0 = wk(ret[0][0]);
      const half = Math.ceil((wk(ret.at(-1)[0]) - w0 + 1) / 2), lx = 20, z = Math.min(30, (W - lx) / half), blk = z * 5 + 34;
      let o = '', lab = '';
      s.setAttribute('height', blk * 2 - 8);
      [0, 1].forEach(b => ['一', '', '三', '', '五'].forEach((t, i) => { o += tx(0, 20 + b * blk + i * z + z * .72, t); }));
      ret.forEach(([d, v], i) => {
        const n = wk(d) - w0, b = n < half ? 0 : 1, X = lx + n % half * z, dow = (new Date(ut(d)).getUTCDay() + 6) % 7;
        if (i && d.slice(5, 7) !== ret[i - 1][0].slice(5, 7) && X < W - 22) lab += tx(X, 12 + b * blk, +d.slice(5, 7) + '月');
        if (dow < 5) o += `<rect class="hit" data-d="${d}" x="${(X + .9).toFixed(1)}" y="${(20 + b * blk + dow * z + .9).toFixed(1)}" width="${(z - 1.8).toFixed(1)}" height="${(z - 1.8).toFixed(1)}" rx="3" style="fill:${shade(v)}" ${d === selC ? 'stroke="var(--ink)" stroke-width="2"' : ''}/>`;
      });
      s.innerHTML = o + lab;
      const [d, v, m] = ret.find(k => k[0] === selC), sg = n => (n >= 0 ? '+' : '') + n.toFixed(1);
      $('cr').innerHTML = `<span><b>${day(d)}${d === worst[0] ? ' 最慘的一天' : ''}</b>${m === null ? '大盤當天的資料還沒到' : `大盤當天 ${sg(m)}%`}</span><span><b class="${v >= 0 ? 'u' : 'd'}">${sg(v)}%</b>換成今天約${v < 0 ? '少' : '多'} ${cash(T * v / 100)} 元</span>`;
    }

    /* 標題由資料算出；資料不夠的圖整張不放 */
    $('th').textContent = N > 3 ? `你有 ${Math.round((share[0] + share[1] + share[2]) * 100)}% 的錢放在前三檔` : `你有 ${Math.round(share[0] * 100)}% 的錢放在${D.n[0]}`;
    const has = {together: order.length > 2, worth: full.length > 0, year: ret.length > 0};
    Object.keys(has).forEach(k => { if (!has[k]) $(k).remove(); });
    if (has.together) {
      $('ch').textContent = links.length ? `${D.n[lead]}最常跟其他檔一起漲跌` : '你的股票不太會一起漲跌，有分散到';
      if (full.length > cast.length) $('cp').append('只放最大的 12 檔。');
    }
    if (has.worth) {
      const best = full.reduce((a, i) => D.yr[i] > D.yr[a] ? i : a), up = D.yr[best] > 0 ? '漲最多' : '跌最少';
      $('wh').textContent = full.length < 2 ? `${D.n[best]}平常一天漲跌約 ${D.sd[best].toFixed(1)}%` : selB === best ? `${D.n[best]}每天漲跌最大，一年也${up}` : `${D.n[selB]}每天漲跌最大，一年${up}的是${D.n[best]}`;
    }
    if (has.year) {
      const count = k => ret.filter(r => r[k] !== null && r[k] <= -5).length;
      $('kh').textContent = count(1) ? `一年有 ${count(1)} 天跌超過 5%，大盤有 ${count(2)} 天` : `你的持股最慘一天跌 ${Math.abs(worst[1]).toFixed(1)}%`;
      $('sc').innerHTML = '<span>跌多</span>' + [-8, -5, -2.5, -.3, .3, 2.5, 5, 8].map(v => `<i style="background:${shade(v)}"></i>`).join('') + '<span>漲多</span>';
    }
    $('ft').textContent = '用過去一年的收盤價估算，沒有把配息加回去。這是估計，不是預測，也不是投資建議。'
      + (D.short.length ? `${D.short.join('、')}上市不到一年，沒放進一年走勢和後面幾張圖。` : '')
      + (D.guess.length ? `${D.guess.join('、')}資料太少，先當成跟大盤一起漲跌。` : '')
      + (D.skipped.length ? `${D.skipped.join('、')}沒有股價資料，沒算進來。` : '');

    const money = () => { hero(); tree(); trial(); };
    const draw = () => { money(); if (has.together) ring(); if (has.worth) { bub(); strip(); } if (has.year) cal(); };
    $('drop').addEventListener('input', e => { p = +e.target.value; money(); });
    if (window.StockBotSlide) window.StockBotSlide($('drop'));
    const pick = (id, key, then) => { const s = $(id); if (s) s.addEventListener('click', e => { const g = e.target.closest(`[data-${key}]`); if (g) then(g.dataset[key]); }); };
    pick('tree', 'i', v => { selT = +v; tree(); trial(true); });
    pick('pick', 'k', v => { sold = +v; trial(true); });
    pick('ring', 'i', v => { selR = +v; ring(); });
    pick('bub', 'i', v => { selB = +v; bub(); strip(); });
    pick('cal', 'd', v => { selC = v; cal(); });

    let lastW = 0, hid = masked(), seen = null, grow = null;
    if (!still) {
      grow = new IntersectionObserver(es => {  // 看不到時水波停下來，省電
        const near = es.at(-1).isIntersecting;
        $('cmp').classList.toggle('sway', near);
        if (!near || !waiting || !lastW) return;
        waiting = false;
        const end = goal();
        run([{...end, v: end.now, filling: true}, 800], [end, 900]);
      }, {threshold: .4});
      grow.observe($('cmp'));
    }
    const size = new ResizeObserver(() => { const w = $('hero').clientWidth; if (w && w !== lastW) { lastW = w; draw(); } });
    size.observe(host);
    const look = new MutationObserver(() => { host.toggleAttribute('data-dark', /^(night|neon)$/.test(document.documentElement.dataset.uiTheme || '')); if (lastW && has.worth) strip(); });
    look.observe(document.documentElement, {attributes: true, attributeFilter: ['data-ui-theme']});
    const hide = () => setTimeout(() => { if (masked() !== hid) { hid = masked(); if (lastW) { money(); if (has.year) cal(); } } });
    document.addEventListener('click', hide, true);
    if (has.worth && !calm.matches) {
      seen = new IntersectionObserver(es => {
        if (!es[0].isIntersecting) return;
        seen.disconnect();
        const t0 = performance.now(), go = n => { const t = Math.min(1, Math.max(0, n - t0) / 800); strip(1 - (1 - t) ** 3); if (t < 1 && host.isConnected) requestAnimationFrame(go); };
        requestAnimationFrame(go);
      }, {threshold: .35});
      seen.observe($('strip'));
    }
    return () => { size.disconnect(); look.disconnect(); if (seen) seen.disconnect(); if (grow) grow.disconnect(); cancelAnimationFrame(timer); document.removeEventListener('click', hide, true); };
  }

  /* 頁面每檔的市值會跟著現價走，用它來算才會和上面的總市值一致 */
  function freshen(data, app) {
    const v = data.v.map((old, i) => {
      const card = app.querySelector(`[data-position-code="${CSS_escape(data.code[i])}"]`), now = card && Number(card.dataset.sortValue);
      return now > 0 ? now : old;
    });
    const order = v.map((_, i) => i).sort((a, b) => v[b] - v[a]), out = {...data};
    for (const k of ['code', 'n', 'g', 'b', 'sd', 'yr', 'px', 'r']) out[k] = order.map(i => data[k][i]);
    out.v = order.map(i => v[i]);
    out.c = order.map(i => order.map(j => data.c[i][j]));
    return out;
  }
  const CSS_escape = s => window.CSS && window.CSS.escape ? window.CSS.escape(s) : s;

  function bind() {
    const app = document.getElementById('portfolio-v2'), host = app && app.querySelector('[data-risk-check]'), tab = app && app.querySelector('[data-p2-view="risk"]');
    if (!host || !tab || host.riskBound) return;
    host.riskBound = true;
    if (!host.shadowRoot) host.attachShadow({mode: 'open'});
    let stop = null, state = '';
    const note = html => { host.shadowRoot.innerHTML = `<style>${CSS}</style><section class="wait">${html}</section>`; };
    function load() {
      if (state) return;
      state = 'loading';
      note('<i></i><span>正在讀你持股一年的股價…<br>第一次大約要幾秒</span>');
      let token = '';
      try { token = new URLSearchParams(location.search).get('t') || localStorage.getItem('stockbot_web_token') || ''; } catch (e) {}
      fetch('/web/api/positions/risk' + (token ? '?t=' + encodeURIComponent(token) : ''), {credentials: 'same-origin', cache: 'no-store'})
        .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(j => {
          if (!host.isConnected) return;
          if (!j.data) { state = j.retry ? '' : 'empty'; note(`<span>${esc(j.note)}</span>${j.retry ? '<button type="button">再試一次</button>' : ''}`); }
          else {
            const data = freshen(j.data, app);
            state = 'ready'; stop = mount(host, data);
            host.riskData = data;  // 崩盤重播用同一份市值
            host.dispatchEvent(new CustomEvent('stockbot:risk-ready'));
          }
        })
        .catch(() => { if (!host.isConnected) return; state = ''; note('<span>現在讀不到股價，等一下再試。</span><button type="button">再試一次</button>'); });
    }
    host.shadowRoot.addEventListener('click', e => { if (e.target.closest('.wait button')) load(); });
    tab.addEventListener('click', load);
    if (tab.getAttribute('aria-selected') === 'true') load();
    document.addEventListener('stockbot:pageleaving', function leave() { if (stop) stop(); stop = null; document.removeEventListener('stockbot:pageleaving', leave); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind, {once: true}); else bind();
  document.addEventListener('stockbot:page-ready', bind);
  document.addEventListener('stockbot:pagecontentready', bind);
})();
