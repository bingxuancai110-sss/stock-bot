/* 持股頁「加減碼」：大盤 K 線加賣出價、買回價，照大盤兩份規則算每檔賣或買幾股。
 * 和體檢一樣畫在 shadow root 裡，顏色跟著目前風格的 --st-* 走。紅漲綠跌，賣出線綠、買回線紅。 */
(function () {
  'use strict';
  const CSS = `
:host{display:block;--ink:var(--st-ink);--sub:var(--st-ink-soft);--line:var(--st-sep,var(--st-line));--card:var(--st-surface);--up:var(--st-up);--dn:var(--st-down);--me:var(--st-accent);font:15px/1.55 var(--st-font);color:var(--ink);font-variant-numeric:tabular-nums;-webkit-tap-highlight-color:transparent}
*{box-sizing:border-box;min-width:0;margin:0}
section{background:var(--card);border-block:1px solid var(--line);padding:18px 16px;margin-top:10px}
section:first-child{margin-top:0}
h2{font-size:19px;line-height:1.35;font-weight:700}.sub{color:var(--sub);font-size:13.5px}
.s{color:var(--dn)}.b{color:var(--up)}
.tag{display:inline-block;font-size:13px;font-weight:700;border-radius:20px;padding:3px 11px;background:color-mix(in srgb,currentColor 12%,transparent)}
.tag.q{color:var(--sub)}
.when{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.say{font-size:32px;line-height:1.25;font-weight:750;letter-spacing:-.01em;margin-top:10px}.say small{font-size:18px;font-weight:700}
.bar{position:relative;height:14px;border-radius:7px;background:color-mix(in srgb,var(--ink) 8%,transparent);margin:18px 0 8px}
.bar i{position:absolute;inset:0 auto 0 0;border-radius:7px;background:var(--me)}
.bar u{position:absolute;top:-6px;bottom:-6px;width:3px;margin-left:-1.5px;border-radius:2px;background:var(--ink)}
.pair{display:flex;justify-content:space-between;align-items:baseline;gap:10px}
.pair b{font-size:24px;font-weight:750;margin-left:4px}
.list{margin-top:12px}
.row{display:grid;grid-template-columns:1fr auto 5.6em;align-items:baseline;gap:10px;padding:11px 0;border-top:1px solid var(--line)}
.row b{font-size:15.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.row span{text-align:right;color:var(--sub);font-size:13px}
.more{display:block;width:100%;min-height:44px;border:0;border-top:1px solid var(--line);background:none;color:var(--me);font:inherit;font-weight:700;font-size:14px}
.note{font-size:12.5px;color:var(--sub);margin-top:8px}
.head{display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap}
.head b{font-size:22px}
.read{font-size:12.5px;color:var(--sub);min-height:38px;margin:2px 0}
svg{display:block;width:100%;touch-action:pan-y}text{font-size:11px;fill:var(--sub);font-family:var(--st-num-font)}
.range{display:flex;gap:6px;margin-top:10px}
.range button{flex:1;min-height:36px;border:0;border-radius:10px;background:color-mix(in srgb,var(--ink) 5%,transparent);color:var(--sub);font:inherit;font-size:13.5px}
.range [aria-pressed=true]{background:var(--ink);color:var(--card);font-weight:700}
.levels{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:12px}
.level{border-radius:14px;padding:11px 12px;background:color-mix(in srgb,currentColor 9%,transparent)}
.level span{display:block;font-size:13px;font-weight:700}.level b{display:block;font-size:23px;line-height:1.3}
.level em{display:block;font-style:normal;font-size:12.5px;color:var(--sub)}
details summary{cursor:pointer;font-weight:700;min-height:32px}
table{width:100%;border-collapse:collapse;font-size:13.5px;margin:8px 0}th,td{text-align:right;padding:7px 2px;border-top:1px solid var(--line)}th{font-weight:400;color:var(--sub)}th:first-child,td:first-child{text-align:left}
ol{padding-left:18px;font-size:13.5px;color:var(--sub);margin-top:10px}
.wait{min-height:220px;display:grid;place-content:center;justify-items:center;gap:12px;text-align:center;color:var(--sub)}
.wait button{font:inherit;font-weight:700;color:var(--st-on-accent,#fff);background:var(--me);border:0;border-radius:22px;min-height:44px;padding:0 22px}
@media(prefers-reduced-motion:no-preference){.wait i{width:26px;height:26px;border-radius:50%;border:3px solid var(--line);border-top-color:var(--me);animation:sp .8s linear infinite}@keyframes sp{to{transform:rotate(1turn)}}}
@media(max-width:699px){section{margin-inline:calc(50% - 50vw)}}
@media(min-width:700px){section{border:1px solid var(--line);border-radius:var(--st-radius,16px)}}`;

  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const num = v => Math.round(v).toLocaleString('en-US');
  const day = d => +d.slice(5, 7) + '/' + +d.slice(8);
  const masked = () => window.__stockbotHomePrivacyMasked === true;
  const hide = v => masked() ? '******' : num(v);
  const NAMES = ['第一份', '第二份'];
  const SHOWN = 3;
  const money = v => masked() ? '******' : v >= 10000 ? `${(v / 10000).toLocaleString('en-US', {maximumFractionDigits: v >= 1000000 ? 0 : 1})} <small>萬</small>` : num(v);
  const wan = v => masked() ? '******' : v >= 10000 ? `${(v / 10000).toFixed(1)} 萬` : `${num(v)} 元`;

  function signal(M) {
    const d = M.target_pct - M.previous_pct;
    if (!d || !M.halves.some(h => h.changed)) return '<span class="tag q">今天沒有新訊號</span>';
    return `<span class="tag ${d < 0 ? 's' : 'b'}">今天${d < 0 ? '賣出' : '買回'}訊號，下個交易日收盤做</span>`;
  }

  /* 第一張卡只回答一件事：現在該做什麼。每檔幾股放在 K 線下面。 */
  function answer(P, M) {
    const top = `<div class="when"><span class="sub">${day(M.as_of)} 收盤</span>${signal(M)}</div>`;
    if (!P || (!P.stock && !P.cash)) {
      return `${top}<p class="say">建議持股 ${M.target_pct}%</p><p class="sub">${P ? '記下第一檔持股，這裡會算每檔要賣或買幾股。' : '暫時讀不到持股，等一下再打開。'}</p>`;
    }
    const sell = P.action === 'sell', verb = sell ? '賣' : '買', tone = sell ? 's' : 'b';
    const say = P.action === 'none' ? '<p class="say">不用動</p>' : `<p class="say ${tone}">${verb}約 ${money(P.amount)}${masked() || P.amount < 10000 ? ' 元' : ''}</p>`;
    const notes = [];
    if (!P.cash) notes.push('現金是 0；上面「現金」旁可以填');
    if (P.monthly.length) notes.push(`「每月換」${P.monthly.length} 檔不算在內`);
    if (P.unpriced.length) notes.push(`${esc(P.unpriced.join('、'))}讀不到股價，沒有算`);
    return `${top}${say}
<div class="bar"><i style="width:${P.now_pct}%"></i><u style="left:clamp(2px,${M.target_pct}%,100% - 2px)"></u></div>
<div class="pair sub"><span>現在持股<b>${P.now_pct}%</b></span><span>建議<b>${M.target_pct}%</b></span></div>
${notes.length ? `<p class="note">${notes.join('<br>')}</p>` : ''}`;
  }

  function stocks(P, open) {
    if (!P || !P.rows.length) return '';
    const sell = P.action === 'sell', verb = sell ? '賣' : '買', tone = sell ? 's' : 'b';
    const rows = (open ? P.rows : P.rows.slice(0, SHOWN)).map(r => `<div class="row"><b>${esc(r.name)}</b><b class="${tone}">${verb} ${hide(r.shares)} 股</b><span>${wan(r.value)}</span></div>`).join('');
    const more = P.rows.length > SHOWN ? `<button type="button" class="more" aria-expanded="${open}">${open ? '收起來' : `看全部 ${P.rows.length} 檔`}</button>` : '';
    return `<h2>每檔${verb}幾股</h2><div class="list">${rows}${more}</div>`;
  }

  /* 兩個價位：到哪裡要做什麼。離現在近的放左邊。 */
  function levels(M) {
    const both = M.halves.every(h => h.held), none = M.halves.every(h => !h.held);
    return `<div class="levels">${M.halves.slice().sort((a, b) => Math.abs(a.price - M.close) - Math.abs(b.price - M.close)).map((h, i) => {
      const what = h.held ? (both && i ? '再賣一半' : '賣一半') : (none && i ? '再買一半' : '買回一半');
      const gap = (h.price / M.close - 1) * 100;
      return `<div class="level ${h.held ? 's' : 'b'}"><span>${h.held ? '跌破' : '站回'}就${what}</span><b>${num(h.price)}</b><em>再${gap >= 0 ? '漲' : '跌'} ${Math.abs(gap).toFixed(1)}% 就到</em></div>`;
    }).join('')}</div>`;
  }

  const HISTORY = `<section><details><summary>過去成績和規則</summary>
<table><tr><th>1998–2026</th><th>每年</th><th>最慘跌</th></tr><tr><td>照這套</td><td>9.6%</td><td>-36%</td></tr><tr><td>一直抱著</td><td>8.9%</td><td>-65%</td></tr></table>
<p class="sub">只看 2013 年以後，報酬輸給一直抱著（14.6% 對 16.0%）。每 10 次賣出大約只有 4 次買回更便宜，主要靠少數幾次大跌賺回來。規則是看過歷史才挑的，不保證以後一樣。</p>
<ol><li>持股分成兩份，各看各的，只看大盤收盤。</li>
<li>第一份：從買回後的最高收盤跌超過 8% 就賣；之後從最低收盤彈 5% 買回。</li>
<li>第二份：收盤跌破近 60 日最高收盤的 92% 就賣；回到線上、又比近 20 日低點高 5% 才買回。</li>
<li>訊號出現的下一個交易日收盤執行。這裡只試算，不會下單。</li></ol></details></section>`;

  /* 進場：K 線由左往右長出來，兩條價位線接著拉開，持股比例推到現在的位置。只動畫面，不改數字。 */
  const OUT = 'cubic-bezier(.22,.8,.26,1)', SPRING = 'cubic-bezier(.2,1.2,.35,1)', calm = matchMedia('(prefers-reduced-motion:reduce)');
  const play = (node, from, to, duration, delay = 0, easing = OUT) => { if (node && node.animate && !calm.matches && !document.hidden) node.animate([from, to], {duration, delay, easing, fill: 'backwards'}); };
  function growChart(svg, wide, span) {
    svg.querySelectorAll('.k').forEach(node => {
      const x = parseFloat(node.getAttribute('x') || node.getAttribute('x1')) || 0;
      node.style.transformBox = 'fill-box'; node.style.transformOrigin = '50% 50%';
      play(node, {transform: 'scaleY(0)', opacity: 0}, {transform: 'none', opacity: 1}, 280, x / wide * span, SPRING);
    });
    svg.querySelectorAll('.goal').forEach(node => { node.style.transformBox = 'fill-box'; node.style.transformOrigin = '0 50%'; play(node, {transform: 'scaleX(0)'}, {transform: 'none'}, 420, span * .7); });
    svg.querySelectorAll('.goal-tag,.flag').forEach(node => play(node, {opacity: 0}, {opacity: 1}, 280, span));
  }
  function enter(root) {
    const card = root.getElementById('gap'), fill = card.querySelector('.bar i'), mark = card.querySelector('.bar u');
    play(card.querySelector('.say'), {opacity: 0, transform: 'translateY(14px)'}, {opacity: 1, transform: 'none'}, 420);
    if (fill) { fill.style.transformOrigin = '0 50%'; play(fill, {transform: 'scaleX(0)'}, {transform: 'none'}, 420, 120); }
    play(mark, {opacity: 0, transform: 'translateY(-12px)'}, {opacity: 1, transform: 'none'}, 280, 420, SPRING);
    root.querySelectorAll('.level').forEach((n, i) => play(n, {opacity: 0, transform: 'translateY(18px)'}, {opacity: 1, transform: 'none'}, 420, 280 + i * 90));
    root.querySelectorAll('#stocks .row').forEach((n, i) => play(n, {opacity: 0, transform: 'translateX(24px)'}, {opacity: 1, transform: 'none'}, 280, 420 + i * 45));
  }

  function mount(host, D) {
    const root = host.shadowRoot, M = D.market;
    let open = false;
    const list = stocks(D.plan, open);
    root.innerHTML = `<style>${CSS}</style><section id="gap">${answer(D.plan, M)}</section>
<section><div class="head"><h2>大盤</h2><span><b>${num(M.close)}</b> <span class="${M.close >= M.previous_close ? 'b' : 's'}">${M.close >= M.previous_close ? '▲' : '▼'}${Math.abs((M.close / M.previous_close - 1) * 100).toFixed(2)}%</span></span></div>
<p class="read" id="read"></p><svg id="k" role="img" aria-label="加權指數 K 線與賣出價、買回價"></svg>
<div class="range">${[[63, '3 個月'], [126, '半年'], [250, '1 年']].map(([n, t]) => `<button type="button" data-n="${n}">${t}</button>`).join('')}</div>${levels(M)}</section>
${list ? `<section id="stocks">${list}</section>` : ''}${HISTORY}`;
    const card = root.getElementById('gap'), each = root.getElementById('stocks');
    const paint = () => { card.innerHTML = answer(D.plan, M); if (each) each.innerHTML = stocks(D.plan, open); };
    if (each) each.addEventListener('click', e => { if (e.target.closest('.more')) { open = !open; paint(); } });
    const svg = root.getElementById('k'), read = root.getElementById('read');
    let count = 126, view = null;
    const lines = M.halves.map(h => ({v: h.price, sell: h.held}));
    const resting = '手指點圖，看那天的價格';
    function draw(span) {
      const W = svg.clientWidth || host.clientWidth || 340, H = 240, pad = {l: 2, r: 62, t: 14, b: 20};
      const bars = M.bars.slice(-count), n = bars.length;
      let lo = Math.min(...bars.map(b => b[3]), ...lines.map(l => l.v)), hi = Math.max(...bars.map(b => b[2]), ...lines.map(l => l.v));
      const room = (hi - lo) * .06; lo -= room; hi += room;
      const step = (W - pad.l - pad.r) / n, X = i => pad.l + step * (i + .5), Y = v => pad.t + (hi - v) / (hi - lo) * (H - pad.t - pad.b);
      let out = '';
      bars.forEach((b, i) => {
        const [, o, h, l, c] = b, col = c >= o ? 'var(--up)' : 'var(--dn)', w = Math.max(1, step * .68);
        out += `<line class="k" x1="${X(i)}" x2="${X(i)}" y1="${Y(h)}" y2="${Y(l)}" stroke="${col}" stroke-width="1"/><rect class="k" x="${X(i) - w / 2}" y="${Y(Math.max(o, c))}" width="${w}" height="${Math.max(1, Math.abs(Y(o) - Y(c)))}" fill="${col}"/>`;
      });
      /* 兩條線靠很近時，標籤上下錯開 */
      const tags = lines.map(l => ({...l, y: Y(l.v)})).sort((a, b) => a.y - b.y);
      if (tags[1].y - tags[0].y < 28) { const mid = (tags[0].y + tags[1].y) / 2; tags[0].ty = mid - 14; tags[1].ty = mid + 14; }
      tags.forEach(t => {
        const col = t.sell ? 'var(--dn)' : 'var(--up)', ty = t.ty ?? t.y;
        out += `<line class="goal" x1="${pad.l}" x2="${W - pad.r + 2}" y1="${t.y}" y2="${t.y}" stroke="${col}" stroke-width="1.6" stroke-dasharray="6 4"/>
<text class="goal-tag" x="${W - pad.r + 6}" y="${ty - 2}" style="fill:${col};font-weight:700">${t.sell ? '賣出' : '買回'}</text><text class="goal-tag" x="${W - pad.r + 6}" y="${ty + 11}" style="fill:${col}">${num(t.v)}</text>`;
      });
      M.events.forEach(e => {
        const i = bars.findIndex(b => b[0] === e.d); if (i < 0) return;
        const x = X(i), y = e.buy ? Y(bars[i][3]) + 7 : Y(bars[i][2]) - 7, d = e.buy ? 5 : -5;
        out += `<path class="flag" d="M${x} ${y}l5 ${d * 1.6}h-10z" fill="${e.buy ? 'var(--up)' : 'var(--dn)'}" stroke="var(--card)" stroke-width="1"/>`;
      });
      out += `<text x="${pad.l}" y="${H - 5}">${day(bars[0][0])}</text><text x="${W - pad.r}" y="${H - 5}" text-anchor="end">${day(bars[n - 1][0])}</text><line id="cur" y1="${pad.t}" y2="${H - pad.b}" stroke="var(--sub)" stroke-dasharray="2 3" visibility="hidden"/>`;
      svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('height', H); svg.innerHTML = out;
      view = {bars, X, step, pad, W};
      if (span && svg.clientWidth) growChart(svg, W, span);
      read.textContent = resting;
      root.querySelectorAll('[data-n]').forEach(x => x.setAttribute('aria-pressed', String(+x.dataset.n === count)));
    }
    function point(e) {
      if (!view) return;
      const box = svg.getBoundingClientRect(), x = (e.clientX - box.left) * view.W / box.width;
      const i = Math.max(0, Math.min(view.bars.length - 1, Math.floor((x - view.pad.l) / view.step))), b = view.bars[i];
      const moves = M.events.filter(v => v.d === b[0]).map(v => `${NAMES[v.half === 'a' ? 0 : 1]}${v.buy ? '買回' : '賣出'}訊號`);
      read.innerHTML = `${day(b[0])}　開 ${num(b[1])}　高 ${num(b[2])}<br>低 ${num(b[3])}　收 <b>${num(b[4])}</b>　${moves.join('、')}`;
      const cur = svg.querySelector('#cur'); cur.setAttribute('x1', view.X(i)); cur.setAttribute('x2', view.X(i)); cur.setAttribute('visibility', 'visible');
    }
    svg.addEventListener('pointerdown', point);
    svg.addEventListener('pointermove', point);
    root.querySelectorAll('[data-n]').forEach(x => x.addEventListener('click', () => { if (count === +x.dataset.n) return; count = +x.dataset.n; draw(360); }));
    let width = 0;
    const size = new ResizeObserver(() => { if (svg.clientWidth && svg.clientWidth !== width) { const first = !width; width = svg.clientWidth; draw(first && 700); } });
    width = svg.clientWidth;
    draw(700);
    enter(root);
    size.observe(svg);
    /* 上面的眼睛切換隱藏金額時，跟著遮。點擊被全站處理器攔住了，所以看按鈕狀態 */
    const eye = document.querySelector('#portfolio-v2 [data-home-privacy-toggle]');
    const watch = new MutationObserver(paint);
    if (eye) watch.observe(eye, {attributes: true, attributeFilter: ['aria-pressed']});
    return () => { size.disconnect(); watch.disconnect(); };
  }

  function bind() {
    const app = document.getElementById('portfolio-v2'), host = app && app.querySelector('[data-trim-plan]'), tab = app && app.querySelector('[data-p2-view="trim"]');
    if (!host || !tab || host.trimBound) return;
    host.trimBound = true;
    if (!host.shadowRoot) host.attachShadow({mode: 'open'});
    let stop = null, state = '';
    const note = html => { host.shadowRoot.innerHTML = `<style>${CSS}</style><section class="wait">${html}</section>`; };
    function load() {
      if (state) return;
      state = 'loading';
      note('<i></i><span>正在讀大盤和你的持股…</span>');
      let token = '';
      try { token = new URLSearchParams(location.search).get('t') || localStorage.getItem('stockbot_web_token') || ''; } catch (e) {}
      fetch('/web/api/positions/trim' + (token ? '?t=' + encodeURIComponent(token) : ''), {credentials: 'same-origin', cache: 'no-store'})
        .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(j => {
          if (!host.isConnected) return;
          if (!j.market) { state = ''; note(`<span>${esc(j.note || '現在讀不到大盤資料。')}</span><button type="button">再試一次</button>`); }
          else { state = 'ready'; stop = mount(host, j); }
        })
        .catch(() => { if (!host.isConnected) return; state = ''; note('<span>現在讀不到資料，等一下再試。</span><button type="button">再試一次</button>'); });
    }
    host.shadowRoot.addEventListener('click', e => { if (e.target.closest('.wait button')) load(); });
    tab.addEventListener('click', () => { load(); tab.scrollIntoView({block: 'nearest', inline: 'nearest'}); });
    if (tab.getAttribute('aria-selected') === 'true') load();
    else if (new URLSearchParams(location.search).get('view') === 'trim') setTimeout(() => tab.click(), 0);
    document.addEventListener('stockbot:pageleaving', function leave() { if (stop) stop(); stop = null; document.removeEventListener('stockbot:pageleaving', leave); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind, {once: true}); else bind();
  document.addEventListener('stockbot:page-ready', bind);
  document.addEventListener('stockbot:pagecontentready', bind);
})();
