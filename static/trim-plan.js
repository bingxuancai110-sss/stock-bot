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
.top{display:flex;justify-content:space-between;align-items:flex-end;gap:12px}
.top h2{font-size:26px}.pct{text-align:right;flex:none}.pct b{font-size:46px;line-height:1;font-weight:750;letter-spacing:-.02em}.pct i{font-style:normal;font-size:18px}
.halves{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:14px}
.half{border-radius:12px;padding:10px 12px;border:1.5px dashed var(--line)}
.half.on{border:1.5px solid var(--me);background:color-mix(in srgb,var(--me) 10%,transparent)}
.half span{display:block;font-size:13px;color:var(--sub)}.half b{display:block;font-size:19px}
.half em{font-style:normal;font-size:12.5px;font-weight:700}
.s{color:var(--dn)}.b{color:var(--up)}
.head{display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap}
.head b{font-size:22px}
.read{font-size:12.5px;color:var(--sub);min-height:40px;margin:4px 0}
svg{display:block;width:100%;touch-action:pan-y}text{font-size:11px;fill:var(--sub);font-family:var(--st-num-font)}
.range{display:flex;gap:6px;margin-top:10px}
.range button{flex:1;min-height:36px;border:0;border-radius:10px;background:color-mix(in srgb,var(--ink) 5%,transparent);color:var(--sub);font:inherit;font-size:13.5px}
.range [aria-pressed=true]{background:var(--ink);color:var(--card);font-weight:700}
.meter{position:relative;height:12px;border-radius:6px;background:color-mix(in srgb,var(--ink) 8%,transparent);margin:10px 0 6px}
.meter i{position:absolute;inset:0 auto 0 0;border-radius:6px;background:var(--me)}
.meter u{position:absolute;top:-5px;bottom:-5px;width:3px;margin-left:-1.5px;border-radius:2px;background:var(--ink)}
.row{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:11px 0;border-top:1px solid var(--line)}
.row b{display:block;font-size:15.5px}.row>:last-child{text-align:right;flex:none}
.note{font-size:12.5px;color:var(--sub);padding-top:10px;border-top:1px solid var(--line)}
details summary{cursor:pointer;font-weight:700;min-height:32px}
table{width:100%;border-collapse:collapse;font-size:13.5px;margin:8px 0}th,td{text-align:right;padding:7px 2px;border-top:1px solid var(--line)}th{font-weight:400;color:var(--sub)}th:first-child,td:first-child{text-align:left}
ol{padding-left:18px;font-size:13.5px;color:var(--sub)}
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

  function headline(M) {
    const moved = M.halves.filter(h => h.changed);
    if (!moved.length || M.target_pct === M.previous_pct) return ['今天沒有新訊號', '下一個價位到了才動'];
    const sell = M.target_pct < M.previous_pct, size = Math.abs(M.target_pct - M.previous_pct) === 50 ? '一半' : '全部';
    return [sell ? `<span class="s">賣出訊號：賣${size}</span>` : `<span class="b">買回訊號：買回${size}</span>`, '下一個交易日收盤執行'];
  }

  function hero(M) {
    const [title, sub] = headline(M);
    return `<section><div class="top"><div><p class="sub">${day(M.as_of)} 收盤</p><h2>${title}</h2><p class="sub">${sub}</p></div>
<div class="pct"><p class="sub">建議持股</p><b>${M.target_pct}</b><i>%</i></div></div>
<div class="halves">${M.halves.map((h, i) => `<div class="half${h.held ? ' on' : ''}"><span>${NAMES[i]}・${h.held ? '抱著' : '先空著'}</span>
<em class="${h.held ? 's' : 'b'}">${h.held ? '收盤跌破就賣' : '收盤站回就買'}</em><b class="${h.held ? 's' : 'b'}">${num(h.price)}</b></div>`).join('')}</div></section>`;
  }

  function gap(P, M) {
    if (!P) return '<section><h2>你的持股</h2><p class="sub">暫時讀不到持股，等一下再打開。</p></section>';
    if (!P.stock && !P.cash) return '<section><h2>你的持股</h2><p class="sub">還沒有持股。記下第一檔之後，這裡會算出每檔要賣或買幾股。</p></section>';
    const verb = P.action === 'sell' ? '賣' : '買';
    const say = P.action === 'none' ? '跟建議差不多，不用動' : `照建議約要${verb} <b class="${P.action === 'sell' ? 's' : 'b'}">${hide(P.amount)}</b> 元`;
    const rows = P.rows.map(r => `<div class="row"><div><b>${esc(r.name)}</b><span class="sub">現在 ${hide(r.held)} 股</span></div>
<div><b class="${P.action === 'sell' ? 's' : 'b'}">${verb} ${hide(r.shares)} 股</b><span class="sub">約 ${hide(r.value)} 元</span></div></div>`).join('');
    const notes = [`現金 ${hide(P.cash)} 元（上面「現金」旁的「編輯」可以改）`];
    if (P.monthly.length) notes.push(`${esc(P.monthly.join('、'))}是「每月換」，不加不減`);
    if (P.unpriced.length) notes.push(`${esc(P.unpriced.join('、'))}讀不到股價，沒有算`);
    return `<section><h2>你的持股</h2>
<div class="head sub"><span>現在 <b>${P.now_pct}%</b></span><span>建議 <b>${M.target_pct}%</b></span></div>
<div class="meter"><i style="width:${P.now_pct}%"></i><u style="left:${M.target_pct}%"></u></div>
<p>${say}</p>${P.rows.length ? `<p class="sub">每檔照同樣比例分</p>${rows}` : ''}<p class="note">${notes.join('<br>')}</p></section>`;
  }

  const HISTORY = `<section><details><summary>照這套做的過去成績</summary>
<table><tr><th>1998–2026</th><th>每年</th><th>最慘跌</th></tr><tr><td>照這套</td><td>9.6%</td><td>-36%</td></tr><tr><td>一直抱著</td><td>8.9%</td><td>-65%</td></tr></table>
<p class="sub">只看 2013 年以後，報酬輸給一直抱著（14.6% 對 16.0%）。每 10 次賣出大約只有 4 次買回更便宜，主要靠少數幾次大跌賺回來。規則是看過歷史才挑的，不保證以後一樣。</p></details>
<details><summary>規則怎麼算</summary><ol>
<li>持股分成兩份，各看各的，只看大盤收盤。</li>
<li>第一份：從買回後的最高收盤跌超過 8% 就賣；之後從最低收盤彈 5% 買回。</li>
<li>第二份：收盤跌破近 60 日最高收盤的 92% 就賣；回到線上、又比近 20 日低點高 5% 才買回。</li>
<li>訊號出現的下一個交易日收盤執行。這裡只試算，不會下單。</li></ol></details></section>`;

  function mount(host, D) {
    const root = host.shadowRoot, M = D.market;
    root.innerHTML = `<style>${CSS}</style>${hero(M)}
<section><div class="head"><h2>大盤</h2><span><b>${num(M.close)}</b> <span class="${M.close >= M.previous_close ? 'b' : 's'}">${M.close >= M.previous_close ? '▲' : '▼'}${Math.abs((M.close / M.previous_close - 1) * 100).toFixed(2)}%</span></span></div>
<p class="read" id="read"></p><svg id="k" role="img" aria-label="加權指數 K 線與賣出價、買回價"></svg>
<div class="range">${[[63, '3 個月'], [126, '半年'], [250, '1 年']].map(([n, t]) => `<button type="button" data-n="${n}">${t}</button>`).join('')}</div></section>
<div id="gap">${gap(D.plan, M)}</div>${HISTORY}`;
    const svg = root.getElementById('k'), read = root.getElementById('read');
    let count = 126, view = null;
    const lines = M.halves.map((h, i) => ({v: h.price, sell: h.held, name: NAMES[i]}));
    const resting = () => lines.map(l => `${l.name}${l.sell ? '賣出' : '買回'}價離現在 <span class="${l.sell ? 's' : 'b'}">${l.v >= M.close ? '+' : ''}${((l.v / M.close - 1) * 100).toFixed(1)}%</span>`).join('<br>');
    function draw() {
      const W = svg.clientWidth || host.clientWidth || 340, H = 280, pad = {l: 2, r: 62, t: 14, b: 20};
      const bars = M.bars.slice(-count), n = bars.length;
      let lo = Math.min(...bars.map(b => b[3]), ...lines.map(l => l.v)), hi = Math.max(...bars.map(b => b[2]), ...lines.map(l => l.v));
      const room = (hi - lo) * .06; lo -= room; hi += room;
      const step = (W - pad.l - pad.r) / n, X = i => pad.l + step * (i + .5), Y = v => pad.t + (hi - v) / (hi - lo) * (H - pad.t - pad.b);
      let out = '';
      bars.forEach((b, i) => {
        const [, o, h, l, c] = b, col = c >= o ? 'var(--up)' : 'var(--dn)', w = Math.max(1, step * .68);
        out += `<line x1="${X(i)}" x2="${X(i)}" y1="${Y(h)}" y2="${Y(l)}" stroke="${col}" stroke-width="1"/><rect x="${X(i) - w / 2}" y="${Y(Math.max(o, c))}" width="${w}" height="${Math.max(1, Math.abs(Y(o) - Y(c)))}" fill="${col}"/>`;
      });
      /* 兩條線靠很近時，標籤上下錯開 */
      const tags = lines.map(l => ({...l, y: Y(l.v)})).sort((a, b) => a.y - b.y);
      if (tags[1].y - tags[0].y < 28) { const mid = (tags[0].y + tags[1].y) / 2; tags[0].ty = mid - 14; tags[1].ty = mid + 14; }
      tags.forEach(t => {
        const col = t.sell ? 'var(--dn)' : 'var(--up)', ty = t.ty ?? t.y;
        out += `<line x1="${pad.l}" x2="${W - pad.r + 2}" y1="${t.y}" y2="${t.y}" stroke="${col}" stroke-width="1.6" stroke-dasharray="6 4"/>
<text x="${W - pad.r + 6}" y="${ty - 2}" style="fill:${col};font-weight:700">${t.sell ? '賣出' : '買回'}</text><text x="${W - pad.r + 6}" y="${ty + 11}" style="fill:${col}">${num(t.v)}</text>`;
      });
      M.events.forEach(e => {
        const i = bars.findIndex(b => b[0] === e.d); if (i < 0) return;
        const x = X(i), y = e.buy ? Y(bars[i][3]) + 7 : Y(bars[i][2]) - 7, d = e.buy ? 5 : -5;
        out += `<path d="M${x} ${y}l5 ${d * 1.6}h-10z" fill="${e.buy ? 'var(--up)' : 'var(--dn)'}" stroke="var(--card)" stroke-width="1"/>`;
      });
      out += `<text x="${pad.l}" y="${H - 5}">${day(bars[0][0])}</text><text x="${W - pad.r}" y="${H - 5}" text-anchor="end">${day(bars[n - 1][0])}</text><line id="cur" y1="${pad.t}" y2="${H - pad.b}" stroke="var(--sub)" stroke-dasharray="2 3" visibility="hidden"/>`;
      svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('height', H); svg.innerHTML = out;
      view = {bars, X, step, pad, W};
      read.innerHTML = resting();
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
    root.querySelectorAll('[data-n]').forEach(x => x.addEventListener('click', () => { count = +x.dataset.n; draw(); }));
    let width = 0;
    const size = new ResizeObserver(() => { if (svg.clientWidth && svg.clientWidth !== width) { width = svg.clientWidth; draw(); } });
    size.observe(svg);
    draw();
    /* 上面的眼睛切換隱藏金額時，跟著遮。點擊被全站處理器攔住了，所以看按鈕狀態 */
    const eye = document.querySelector('#portfolio-v2 [data-home-privacy-toggle]');
    const watch = new MutationObserver(() => { root.getElementById('gap').innerHTML = gap(D.plan, M); });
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
