/* 選股台「策略研究」：六種看法各一張圖＋一份名單，點股票看它的整理。
 * 整塊畫在 shadow root 裡，不受頁面其他樣式影響，顏色跟著目前風格的 --st-* 走。
 * 只畫後端算好的數字 (strategy_lab_view.py)，這裡不改任何選股計算。 */
(function () {
  'use strict';
  if (window.StockBotStrategyLab) return;
  const OUT = 'cubic-bezier(.22,.8,.26,1)', BEAT = 900, FIRST = 10;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const CSS = `
:host{display:block;--card:var(--st-surface,#fff);--ink:var(--st-ink,#13283B);--soft:var(--st-ink-soft,#4D6074);--faint:var(--st-ink-faint,#6B7D8E);--line:var(--st-line,#E1E7ED);--tint:color-mix(in srgb,var(--ink) 6%,transparent);--ac:var(--st-accent,#1F5A85);--on:var(--st-on-accent,#fff);--up:var(--st-up,#E0383B);--dn:var(--st-down,#0F9D63);
--c0:#1F5A85;--c1:#E39A26;--c2:#7C63C7;--c3:#3FA2DB;--t0:#1F5A85;--t1:#9A5B00;--t2:#674DB4;--t3:#1A6F9F;color:var(--ink);font:14px/1.5 var(--st-font,system-ui,sans-serif);font-variant-numeric:tabular-nums;-webkit-tap-highlight-color:transparent}
:host([data-dark]){--c0:#5B9FE0;--c1:#F0B04A;--c2:#A98FEF;--c3:#5FD0E6;--t0:#8CC0F0;--t1:#F0B04A;--t2:#BDA8F5;--t3:#7FDCEC}
*{box-sizing:border-box;margin:0;min-width:0}button,a{font:inherit;color:inherit;border:0;background:none;padding:0;text-align:left;text-decoration:none;cursor:pointer}
button:focus-visible,a:focus-visible,.slides:focus-visible{outline:2px solid var(--ac);outline-offset:-2px}
svg{display:block}text{font-family:inherit}.up{color:var(--up)}.dn{color:var(--dn)}
.pick{position:relative;display:grid;grid-template-columns:repeat(3,1fr);gap:4px;padding:4px;border-radius:16px;background:var(--tint);margin-bottom:12px}
.pick>i{position:absolute;left:0;top:0;border-radius:12px;background:var(--ac);transition:transform .2s ${OUT}}
.pick button{position:relative;display:flex;align-items:center;justify-content:center;gap:6px;height:44px;font-weight:600;color:var(--soft);transition:color .2s ${OUT}}
.pick svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}.pick [aria-pressed=true]{color:var(--on);font-weight:700}
.card{background:var(--card);border-radius:var(--st-radius,18px);box-shadow:var(--st-shadow,0 1px 2px rgba(16,40,64,.04),0 6px 18px rgba(16,40,64,.05));overflow:hidden;margin-bottom:12px}
.hd{padding:16px 16px 0}.hd h3{font-size:20px;line-height:1.35;font-weight:700;text-wrap:balance}.hd u{text-decoration:none;white-space:nowrap}.hd p{font-size:13px;color:var(--soft);margin-top:3px}
.names{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;padding:12px 16px 4px}.names::-webkit-scrollbar{display:none}
.names button{flex:none;min-height:36px;padding:0 13px;border-radius:99px;background:var(--tint);color:var(--soft);font-weight:600;font-size:13.5px}.names [aria-pressed=true]{background:var(--ac);color:var(--on)}
.plot svg{width:100%;height:auto;overflow:visible}
.slides{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:none;overscroll-behavior-x:contain}.slides::-webkit-scrollbar{display:none}
.slide{flex:0 0 100%;scroll-snap-align:start;scroll-snap-stop:always;display:flex;align-items:center;gap:20px;padding:14px 18px 10px}.slide>div{flex:1}
.who{font-size:19px;font-weight:700}.who small,.nm small{font-size:12px;font-weight:500;color:var(--faint);margin-left:6px}
.key{display:flex;align-items:center;gap:8px;padding:5px 0;color:var(--soft)}.key i,.lg i{flex:none;width:10px;height:10px;border-radius:50%}.key b{margin-left:auto;font-size:17px;color:var(--ink)}.key small{font-size:11.5px;color:var(--faint)}
.dots{display:flex;justify-content:center;gap:5px;padding:4px 0 14px}.dots i{width:6px;height:6px;border-radius:3px;background:var(--ink);opacity:.16;transition:width .2s ${OUT}}.dots .on{width:18px;background:var(--ac);opacity:1}
.foc{display:flex;align-items:center;gap:12px;width:calc(100% - 24px);min-height:44px;margin:12px;padding:11px 14px;border-radius:14px;background:var(--tint)}.foc span{flex:1}.foc b{font-size:16px}.foc small{display:block;font-size:12.5px;color:var(--soft)}.foc strong{font-size:20px}.foc::after,.go::after{content:"›";color:var(--faint);font-size:20px}
.lg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--soft);padding:6px 16px 0}.lg span{display:flex;align-items:center;gap:5px}.lg i{border-radius:3px}.lg .dash{width:14px;height:0;border-radius:0;border-top:2px dashed var(--faint)}
.sec{display:flex;justify-content:space-between;align-items:baseline;gap:12px;padding:14px 16px 6px}.sec b{font-size:15px;flex:none}.sec span{font-size:12px;color:var(--faint);text-align:right}
.row{display:flex;align-items:center;gap:12px;width:100%;min-height:56px;padding:10px 16px;border-top:1px solid var(--tint)}.sec+.row,.cols+.row{border-top:0}.row:active,.foc:active{background:color-mix(in srgb,var(--ink) 10%,transparent)}
.nm{flex:1}.nm b{font-size:16px}.nm em{display:block;font-style:normal;font-size:12px;color:var(--soft);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.nm .t{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.val{text-align:right;min-width:72px}.val b{display:block;font-size:17px;line-height:1.3}.val small{font-size:11.5px;color:var(--faint);white-space:nowrap}
.v4,.cols{display:grid;grid-template-columns:repeat(4,1fr);font-size:13px;font-weight:600}.v3{grid-template-columns:repeat(3,1fr)}.cols{padding:2px 16px 2px 78px;font-size:12px}.cols.v3{padding-left:16px;grid-template-columns:1.5fr 1fr 1fr 1fr;text-align:right;color:var(--faint)}
.no{color:var(--faint)!important;font-weight:500}.no.x{text-decoration:line-through}
.trio{display:grid;grid-template-columns:1.5fr 1fr 1fr 1fr;align-items:center;text-align:right;gap:0}.trio .nm{text-align:left}.trio>b{font-size:14px;color:var(--ac)}
.bar{height:8px;border-radius:4px;background:var(--tint);overflow:hidden}.bar i{display:block;height:100%;border-radius:4px;background:var(--ac)}
.pay{padding:14px 16px 0}.pay div{display:flex;justify-content:space-between;font-size:13px;color:var(--soft);margin-bottom:5px}.pay b{color:var(--ink);font-size:15px}.pay i{display:block;height:30px;border-radius:9px;margin-bottom:12px;transform-origin:left}
.tiles{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;padding:2px 12px 0}.tiles>div{padding:9px 12px;border-radius:12px;background:var(--tint)}.tiles small{display:block;font-size:12px;color:var(--soft)}.tiles b{font-size:16px}
.more{display:block;width:100%;min-height:48px;text-align:center;border-top:1px solid var(--tint);font-weight:600;color:var(--ac)}
.rules{padding:16px 16px 0}.rules h4{font-size:15px;margin-bottom:14px}.step{position:relative;display:grid;grid-template-columns:34px 1fr;gap:12px;padding-bottom:18px}.step>i{display:grid;place-items:center;width:34px;height:34px;border-radius:50%;background:var(--ac);color:var(--on);font-style:normal;font-weight:800;font-size:15px}
.step:not(:last-child)::before{content:"";position:absolute;left:16px;top:38px;bottom:4px;width:2px;background:var(--line)}.step b{display:block;padding-top:6px;font-size:15px}.step p{font-size:13px;line-height:1.65;color:var(--soft);margin-top:4px}.step ul{display:flex;flex-wrap:wrap;gap:6px;list-style:none;padding:0;margin-top:10px}.step li{padding:5px 10px;border-radius:9px;background:var(--tint);font-size:12.5px;font-weight:600;color:var(--soft)}
.foot{display:flex;align-items:center;justify-content:space-between;font-size:12.5px;color:var(--soft);padding:0 4px 8px}.foot button{min-height:44px;padding:0 8px;font-weight:600;color:var(--ac)}
.void{padding:34px 20px;text-align:center;color:var(--soft)}.void b{display:block;font-size:16px;color:var(--ink);margin-bottom:4px}.void button{margin-top:14px;min-height:44px;padding:0 22px;border-radius:22px;background:var(--ac);color:var(--on);font-weight:700}
.wait{background:var(--tint);border-radius:18px;margin-bottom:12px}.wait p{text-align:center;color:var(--soft);padding-top:120px}
.check{display:grid;grid-template-columns:26px 1fr auto;align-items:center;gap:10px;padding:10px 16px;border-top:1px solid var(--tint)}.sec+.check{border-top:0}.check>i{display:grid;place-items:center;width:24px;height:24px;border-radius:50%;font-style:normal;font-weight:700;font-size:13px;background:var(--ac);color:var(--on)}.check.off>i{background:var(--tint);color:var(--faint)}.check small{display:block;font-size:12px;color:var(--faint)}.check>b{font-size:17px}
.tags{display:flex;flex-wrap:wrap;gap:6px;padding:4px 16px 16px}.tags span{padding:6px 12px;border-radius:99px;background:var(--tint);font-size:13px;font-weight:600;color:var(--soft)}
.go{display:flex;align-items:center;justify-content:space-between;min-height:52px;padding:0 18px;border-radius:16px;background:var(--ac);color:var(--on);font-weight:700}.go::after{color:inherit}
@media(prefers-reduced-motion:no-preference){.wait{animation:w 1.4s ease-in-out infinite}@keyframes w{50%{opacity:.55}}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
@media(max-width:359px){.slide *{white-space:nowrap}.slide{gap:14px;padding-inline:14px}.slide>svg{width:102px;height:102px}}
@media(min-width:760px){.plot svg{max-width:560px;margin-inline:auto}.slide{justify-content:center}.slide>div{flex:0 1 260px}}`;

  const ICONS = {
    '四因子複合': '<path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z"/>', '營收動能': '<path d="M5 20v-7M12 20V9M19 20V4"/>',
    '價格動能': '<path d="M3 17l6-6 4 4 8-9M15 6h6v6"/>', 'ROE品質': '<path d="M12 3v18M16.5 7.500c-1-1.5-8-2.5-8 1.200 0 4 8 2 8 6 0 3.5-7.5 3-9 .8"/>',
    '低波動': '<path d="M2 12h4l2-3 3 6 3-6 2 3h6"/>', '價值': '<path d="M3 12l9-9h8v8l-9 9zM16 8h.01"/>'
  };
  const NAMES = { '四因子複合': '四項', '營收動能': '營收', '價格動能': '漲勢', 'ROE品質': '獲利', '低波動': '穩定', '價值': '便宜' };
  const FOUR = ['賺錢', '漲勢', '穩定', '營收'], FIELD = ['roe', 'ret', 'vol', 'rev'];
  const POOL = { k: '找', t: '先湊 180 檔', p: '從黑馬名單開始，不夠再補今年營收成長前面的公司。' };
  const HONEST = { k: '比', t: '這是看股票的角度，不是買進訊號', p: '過去回測這類排名，沒有一種能穩定贏過大盤。' };
  const RULES = {
    '四因子複合': [POOL, { k: '選', t: '四項過兩項以上才列', li: ['賺錢：ROE 15% 以上', '漲勢：近半年有漲', '穩定：起伏比一半的股票小', '營收：今年累計成長 10% 以上'] }, { k: '排', t: '過越多項越前面', p: '一樣多就比分數，穩定占四成，其他三項各兩成。股價資料不夠半年的，漲勢看三個月。' }, HONEST],
    '營收動能': [{ k: '找', t: '有公布月營收的公司都看' }, { k: '選', t: '今年累計營收成長 10% 到 150%', p: '超過 150% 通常是去年太低，或一次認列，不列。' }, { k: '排', t: '成長越多越前面', p: '建商交屋、券商這類公司，營收本來就大起大落。' }, HONEST],
    '價格動能': [POOL, { k: '排', t: '近半年漲越多越前面', p: '股價資料不夠半年的看三個月，名單上會寫。' }, HONEST],
    'ROE品質': [POOL, { k: '算', t: '股東放 100 元，一年賺幾元', p: '這就是 ROE。用最新一季累計財報推算一整年，賺一次的錢也會算進去。' }, { k: '排', t: '賺越多越前面' }, HONEST],
    '低波動': [POOL, { k: '算', t: '平常一天漲跌多少', p: '用近半年每天的漲跌算。' }, { k: '排', t: '起伏越小越前面', p: '起伏小不等於不會跌，慢慢跌的也會上榜。' }, HONEST],
    '價值': [POOL, { k: '算', t: '三個數字一起看', li: ['本益比：越低越好', '股價淨值比：越低越好', '殖利率：越高越好'] }, { k: '排', t: '三項平均排名越好越前面', p: '沒有資料的項目不算。便宜常常有原因，像獲利只有一次。' }, HONEST]
  };

  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const has = v => v != null && isFinite(v);
  // 一千趴以上改說幾倍，比較好懂也不會撐破版面。
  const pct = v => !has(v) ? '—' : v >= 1000 ? Math.round(v / 100 + 1).toLocaleString() + ' 倍' : (Math.round(v) > 0 ? '+' : '') + Math.round(v) + '%';
  const tone = v => !has(v) || Math.round(v) === 0 ? '' : v > 0 ? 'up' : 'dn';
  const price = v => has(v) ? v.toLocaleString('zh-TW', { maximumFractionDigits: 2 }) : '—';
  const text4 = (s, k) => !has(s[FIELD[k]]) ? '—' : k === 0 ? Math.round(s.roe) + '%' : k === 2 ? s.vol.toFixed(1) + '%' : pct(s[FIELD[k]]);
  const month = p => Number(String(p).slice(-2));
  const dark = () => /^(night|neon)$/.test(document.documentElement.dataset.uiTheme || '');

  function spark(px, w = 84, h = 32) {
    if (!px || px.length < 2) return '';
    const lo = Math.min(...px), hi = Math.max(...px), c = px[px.length - 1] >= px[0] ? 'var(--up)' : 'var(--dn)';
    const at = px.map((v, i) => [(2 + i / (px.length - 1) * (w - 6)).toFixed(1), (h - 3 - (v - lo) / (hi - lo || 1) * (h - 6)).toFixed(1)]);
    const end = at[at.length - 1];
    return `<svg width="${w}" height="${h}" aria-hidden="true"><path d="M${at.join('L')}" fill="none" stroke="${c}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/><circle cx="${end[0]}" cy="${end[1]}" r="2.6" fill="${c}"/></svg>`;
  }
  function rings(share, ok, size, width, gap) {
    let out = '';
    for (let k = 0; k < 4; k++) {
      const r = size / 2 - width / 2 - k * (width + gap), all = 2 * Math.PI * r, part = ok[k] ? Math.max(.06, share[k]) * .985 * all : 0, mid = size / 2;
      out += `<circle cx="${mid}" cy="${mid}" r="${r}" fill="none" stroke="var(--c${k})" stroke-opacity=".17" stroke-width="${width}"/>`;
      if (part) out += `<circle data-part="${part.toFixed(1)}" data-all="${all.toFixed(1)}" cx="${mid}" cy="${mid}" r="${r}" fill="none" stroke="var(--c${k})" stroke-width="${width}" stroke-linecap="round" stroke-dasharray="${part.toFixed(1)} ${all.toFixed(1)}" transform="rotate(-90 ${mid} ${mid})"/>`;
    }
    return `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" style="flex:none" aria-hidden="true">${out}</svg>`;
  }
  function revenueChart(rv) {
    const top = Math.max(...rv.map(m => Math.max(m[1], m[2] || 0))) || 1, wan = top < 1, unit = wan ? 10000 : 1;
    const step = 330 / rv.length, wide = Math.min(26, step / 2 - 4), base = 176, tall = v => Math.max(3, v / top * 144);
    const show = v => { v *= unit; return v >= 100 ? Math.round(v).toLocaleString() : v.toFixed(1); };
    let g = `<line x1="14" x2="344" y1="${base}" y2="${base}" stroke="var(--line)"/>`;
    rv.forEach((m, i) => {
      const x = 14 + i * step + (step - wide * 2 - 3) / 2, last = i === rv.length - 1;
      if (has(m[2])) g += `<rect data-rise x="${x}" y="${base - tall(m[2])}" width="${wide}" height="${tall(m[2])}" rx="6" fill="var(--faint)" opacity=".34"/>`;
      g += `<rect data-rise x="${x + wide + 3}" y="${base - tall(m[1])}" width="${wide}" height="${tall(m[1])}" rx="6" fill="var(--ac)" opacity="${last ? 1 : .62}"/>`
        + `<text x="${x + wide * 1.5 + 3}" y="${base - tall(m[1]) - 7}" font-size="12" font-weight="700" text-anchor="middle" fill="var(--ink)">${show(m[1])}</text>`
        + `<text x="${x + wide + 1.5}" y="${base + 19}" font-size="12" text-anchor="middle" fill="${last ? 'var(--ink)' : 'var(--faint)'}" font-weight="${last ? 700 : 500}">${month(m[0])}月</text>`;
    });
    return `<div class="plot" style="padding-top:8px"><svg viewBox="0 0 358 200" role="img" aria-label="每月營收和去年同月">${g}</svg></div><div class="lg"><span><i style="background:var(--faint);opacity:.45"></i>去年同月</span><span><i style="background:var(--ac)"></i>今年（${wan ? '萬元' : '億元'}）</span></div>`;
  }

  const labs = new WeakMap();
  function Lab(host, options) {
    const root = host.shadowRoot || host.attachShadow({ mode: 'open' });
    let data = null, key = '四因子複合', chosen = {}, open = {}, busy = false;
    const look = () => host.toggleAttribute('data-dark', dark());
    look(); new MutationObserver(look).observe(document.documentElement, { attributes: true, attributeFilter: ['data-ui-theme'] });
    const stock = code => data.stocks[code] || { name: code };
    const $ = s => root.querySelector(s), $$ = s => [...root.querySelectorAll(s)];
    const moving = () => !reduced.matches && !document.hidden && !!Element.prototype.animate;

    // 在這份名單裡排多前面：第一名 1，最後一名接近 0。
    function shares(codes) {
      const out = {}; codes.forEach(c => { out[c] = []; });
      FIELD.forEach((f, k) => {
        const known = codes.filter(c => has(stock(c)[f])).sort((a, b) => (stock(b)[f] - stock(a)[f]) * (k === 2 ? -1 : 1));
        codes.forEach(c => { const at = known.indexOf(c); out[c][k] = at < 0 ? 0 : 1 - at / known.length; });
      });
      return out;
    }
    const names = (codes, on) => `<div class="names">${codes.map(c => `<button type="button" data-name="${esc(c)}" aria-pressed="${c === on}">${esc(stock(c).name)}</button>`).join('')}</div>`;
    const focus = (c, note, value, cls = '') => `<button type="button" class="foc" data-open="${esc(c)}"><span><b>${esc(stock(c).name)}</b> <small style="display:inline">${esc(c)}</small><small>${note}</small></span><strong class="${cls}">${value}</strong></button>`;
    const label = (c, em) => { const s = stock(c); return `<span class="nm"><span class="t" style="display:block"><b>${esc(s.name)}</b><small>${esc(c)}</small></span><em>${em == null ? esc(s.ind || '未分類') : em}</em></span>`; };
    const row = (c, inside) => `<button type="button" class="row" data-open="${esc(c)}">${inside}</button>`;
    const four = (c, ok) => `<span class="v4">${FOUR.map((n, k) => `<span class="${ok[k] ? '' : 'no x'}" style="color:var(--t${k})">${text4(stock(c), k)}</span>`).join('')}</span>`;

    const PAGES = {
      '四因子複合'(codes) {
        const share = shares(codes), ok = c => data.passed[c] || [], all = codes.filter(c => ok(c).filter(Boolean).length === 4), show = all.length ? all : codes.slice(0, 5);
        return {
          hero: `<div class="hd"><h3>${all.length ? all.length + ' 檔四項全過' : '今天沒有四項全過的'}</h3>${all.length ? '' : '<p>先看過最多項的幾檔</p>'}</div><div class="slides" tabindex="0" aria-label="左右滑看下一檔">${show.map(c => { const s = stock(c); return `<button type="button" class="slide" data-open="${esc(c)}">${rings(share[c], ok(c), 150, 12.5, 3)}<div><div class="who">${esc(s.name)}<small>${esc(c)}</small></div>${FOUR.map((n, k) => `<div class="key"><i style="background:var(--c${k})"></i>${n}${k === 1 && s.win ? `<small>${s.win}</small>` : ''}<b class="${ok(c)[k] ? '' : 'no'}">${text4(s, k)}</b></div>`).join('')}</div></button>`; }).join('')}</div><div class="dots">${show.length > 1 ? show.map((_, i) => `<i class="${i ? '' : 'on'}"></i>`).join('') : ''}</div>`,
          note: '圈越滿，在名單裡排越前面', cols: `<div class="cols">${FOUR.map((n, k) => `<span style="color:var(--t${k})">${n}</span>`).join('')}</div>`,
          row: c => row(c, `${rings(share[c], ok(c), 50, 4.6, 1.2)}<span class="nm"><span class="t" style="display:block"><b>${esc(stock(c).name)}</b><small>${esc(c)}</small></span>${four(c, ok(c))}</span>`)
        };
      },
      '營收動能'(codes) {
        const able = codes.filter(c => (stock(c).rv || []).length > 1), list = able.slice(0, 10), on = list.includes(chosen[key]) ? chosen[key] : list[0], s = on && stock(on), last = s && s.rv[s.rv.length - 1];
        const end = codes.map(c => (stock(c).rv || []).slice(-1)[0]).filter(Boolean).map(m => m[0]).sort().pop();
        return {
          hero: on ? `<div class="hd"><h3><u>${esc(s.name)}</u>今年營收是去年的 ${(1 + s.rev / 100).toFixed(1)} 倍</h3></div>${names(list, on)}${revenueChart(s.rv)}${focus(on, `${month(last[0])} 月和去年同月比`, pct(last[3]), tone(last[3]))}` : '',
          note: end ? `今年到 ${month(end)} 月的營收，和去年比` : '今年累計營收，和去年比',
          row: c => { const s = stock(c), rv = s.rv || [], top = Math.max(...rv.map(m => m[1]), 0) || 1, m = rv[rv.length - 1]; return row(c, `${label(c)}<svg width="${rv.length * 13}" height="32" aria-hidden="true">${rv.map((m, i) => { const h = Math.max(3, m[1] / top * 29); return `<rect x="${i * 13 + 1}" y="${31 - h}" width="10" height="${h}" rx="3" fill="var(--ac)" opacity="${i === rv.length - 1 ? 1 : .35}"/>`; }).join('')}</svg><span class="val"><b class="${tone(s.rev)}">${pct(s.rev)}</b><small>${m && has(m[3]) ? `${month(m[0])} 月 ${pct(m[3])}` : ''}</small></span>`); }
        };
      },
      '價格動能'(codes) {
        const list = codes.filter(c => stock(c).win === '半年' && (stock(c).px || []).length > 40).slice(0, 8), on = list.includes(chosen[key]) ? chosen[key] : list[0];
        let hero = '';
        if (on) {
          const W = 358, H = 236, left = 10, right = 286, s = stock(on), lines = list.map(c => stock(c).px.map((v, i, a) => v / a[0]));
          const top = Math.log(Math.max(1.25, ...lines.flat()) * 1.04), low = Math.log(Math.min(.95, ...lines.flat()) * .97), y = v => 12 + (top - Math.log(v)) / (top - low) * (H - 40);
          const path = l => 'M' + l.map((v, i) => (left + i / (l.length - 1) * (right - left)).toFixed(1) + ' ' + y(v).toFixed(1)).join('L');
          let g = [[1, '0%'], [1.5, '+50%'], [2, '+100%'], [4, '+300%'], [10, '+900%']].filter(t => Math.log(t[0]) < top && !(t[0] === 1.5 && top > Math.log(3))).map(t => `<line x1="${left}" x2="${right}" y1="${y(t[0])}" y2="${y(t[0])}" stroke="var(--line)"/><text x="${left}" y="${y(t[0]) + (t[0] === 1 ? 15 : -5)}" font-size="11" fill="var(--faint)">${t[1]}</text>`).join('');
          list.forEach((c, i) => { if (c !== on) g += `<path d="${path(lines[i])}" fill="none" stroke="var(--ac)" stroke-opacity=".28" stroke-width="1.6" stroke-linejoin="round"/>`; });
          const mine = lines[list.indexOf(on)], tint = mine[mine.length - 1] >= 1 ? 'var(--up)' : 'var(--dn)';
          g += `<g data-draw><path d="${path(mine)}L${right} ${y(1)}L${left} ${y(1)}Z" fill="${tint}" opacity=".1"/><path d="${path(mine)}" fill="none" stroke="${tint}" stroke-width="2.8" stroke-linejoin="round"/></g><circle data-end cx="${right}" cy="${y(mine[mine.length - 1])}" r="5" fill="${tint}" stroke="var(--card)" stroke-width="2"/>`;
          const tags = list.map((c, i) => [c, y(lines[i][lines[i].length - 1]) + 4]).sort((a, b) => a[1] - b[1]);
          for (let i = 1; i < tags.length; i++) tags[i][1] = Math.max(tags[i][1], tags[i - 1][1] + 16);
          for (let i = tags.length - 1, max = H - 26; i >= 0; i--, max -= 16) tags[i][1] = Math.min(tags[i][1], max);
          g += tags.map(([c, at]) => `<text data-name="${esc(c)}" x="${right + 10}" y="${at.toFixed(1)}" font-size="12" style="cursor:pointer" font-weight="${c === on ? 700 : 500}" fill="${c === on ? tint : 'var(--soft)'}">${esc(stock(c).name.slice(0, 5))}</text>`).join('');
          g += ['半年前', '三個月前', '現在'].map((t, i) => `<text x="${[left, (left + right) / 2, right][i]}" y="${H - 4}" font-size="11.5" fill="var(--faint)" text-anchor="${['start', 'middle', 'end'][i]}">${t}</text>`).join('');
          hero = `<div class="hd"><h3><u>${esc(s.name)}</u>半年漲 ${pct(s.ret).replace('+', '')}</h3><p>前幾名從同一個起點比</p></div>${names(list, on)}<div class="plot" style="padding:6px 0 0"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="近半年走勢比較">${g}</svg></div>${focus(on, '收盤 ' + price(s.close) + ' 元', pct(s.ret), tone(s.ret))}`;
        }
        return { hero, note: '近半年漲幅', row: c => { const s = stock(c); return row(c, `${label(c)}${spark(s.px)}<span class="val"><b class="${tone(s.ret)}">${pct(s.ret)}</b><small>${s.win === '三個月' ? '近三個月' : price(s.close) + ' 元'}</small></span>`); } };
      },
      'ROE品質'(codes) {
        const list = codes.slice(0, 10), on = list.includes(chosen[key]) ? chosen[key] : list[0], s = on && stock(on), full = Math.max(...codes.map(c => stock(c).roe || 0), 1);
        const n = s ? Math.max(0, Math.min(100, Math.round(s.roe))) : 0;
        const coins = Array.from({ length: 100 }, (_, i) => `<circle ${i < n ? 'data-coin' : ''} cx="${17 + i % 20 * 17}" cy="${14 + Math.floor(i / 20) * 19}" r="6.4" fill="${i < n ? 'var(--c1)' : 'var(--ink)'}" ${i < n ? '' : 'opacity=".1"'}/>`).join('');
        return {
          hero: on ? `<div class="hd"><h3>股東放 100 元，<u>${esc(s.name)}</u>一年賺 ${Math.round(s.roe)} 元</h3></div>${names(list, on)}<div class="plot" style="padding:8px 4px 0"><svg viewBox="0 0 358 106" role="img" aria-label="100 枚硬幣裡有 ${n} 枚是賺來的">${coins}</svg></div>${focus(on, esc(s.ind || '未分類'), Math.round(s.roe) + '%')}` : '',
          note: '股東每 100 元一年賺多少',
          row: c => { const s = stock(c); return row(c, `${label(c)}<span class="bar" style="width:92px"><i style="width:${Math.max(3, (s.roe || 0) / full * 100)}%"></i></span><span class="val" style="min-width:56px"><b>${Math.round(s.roe)} 元</b></span>`); }
        };
      },
      '低波動'(codes) {
        const list = codes.filter(c => (stock(c).day || []).length > 20).slice(0, 10), on = list.includes(chosen[key]) ? chosen[key] : list[0], s = on && stock(on);
        let plot = '';
        if (on) {
          const mid = 84, full = 5, each = 334 / s.day.length, y = v => Math.min(full, Math.abs(v)) / full * 72;
          plot = `<line x1="12" x2="346" y1="${mid}" y2="${mid}" stroke="var(--line)"/>` + s.day.map((v, i) => `<rect data-rise x="${(12 + i * each).toFixed(1)}" y="${(v >= 0 ? mid - y(v) : mid).toFixed(1)}" width="${(each - 1.4).toFixed(1)}" height="${Math.max(1, y(v)).toFixed(1)}" rx="1.5" fill="${v > 0 ? 'var(--up)' : v < 0 ? 'var(--dn)' : 'var(--faint)'}"/>`).join('');
          if (has(data.median)) [-1, 1].forEach(d => { plot += `<line x1="12" x2="346" y1="${mid + d * y(data.median)}" y2="${mid + d * y(data.median)}" stroke="var(--faint)" stroke-dasharray="4 4"/>`; });
        }
        return {
          hero: on ? `<div class="hd"><h3><u>${esc(s.name)}</u>平常一天只動 ${s.vol.toFixed(1)}%</h3></div>${names(list, on)}<div class="plot" style="padding-top:4px"><svg viewBox="0 0 358 168" role="img" aria-label="近 ${s.day.length} 天每天漲跌">${plot}</svg></div><div class="lg"><span>近 ${s.day.length} 天，每天漲跌</span>${has(data.median) ? `<span><i class="dash"></i>一般股票一天動 ${data.median.toFixed(1)}%</span>` : ''}</div>${focus(on, '近半年' + (has(s.px && s.px[0]) && s.px[s.px.length - 1] < s.px[0] ? '跌' : '漲'), s.px ? pct((s.px[s.px.length - 1] / s.px[0] - 1) * 100) : '—', s.px ? tone((s.px[s.px.length - 1] / s.px[0] - 1) * 100) : '')}` : '',
          note: '平常一天漲跌多少', row: c => { const s = stock(c); return row(c, `${label(c)}${spark(s.px)}<span class="val" style="min-width:56px"><b>${has(s.vol) ? s.vol.toFixed(1) + '%' : '—'}</b></span>`); }
        };
      },
      '價值'(codes) {
        const list = codes.filter(c => has(stock(c).pb)).slice(0, 10), on = list.includes(chosen[key]) ? chosen[key] : list[0], s = on && stock(on);
        const pay = s && Math.round(s.pb * 100), wide = s && Math.max(100, pay);
        const cell = (v, ok, t) => has(v) ? `<b class="${ok ? '' : 'no'}">${t}</b>` : '<b class="no">—</b>';
        return {
          hero: on ? `<div class="hd"><h3>花 ${pay} 元，買到<u>${esc(s.name)}</u> 100 元的淨資產</h3></div>${names(list, on)}<div class="pay"><div>你付的<b>${pay} 元</b></div><i data-grow style="width:${pay / wide * 100}%;background:var(--c1)"></i><div>公司帳上的淨資產<b>100 元</b></div><i data-grow style="width:${100 / wide * 100}%;background:var(--ac)"></i></div><div class="tiles"><div><small>照現在賺的，回本要</small><b>${has(s.pe) && s.pe > 0 ? s.pe.toFixed(1) + ' 年' : '沒有資料'}</b></div><div><small>每 100 元一年配息</small><b>${has(s.dy) && s.dy > 0 ? s.dy.toFixed(1) + ' 元' : '沒有資料'}</b></div></div>${focus(on, esc(s.ind || '未分類'), has(s.close) ? price(s.close) + ' 元' : '')}` : '',
          note: '灰色是沒過門檻', cols: '<div class="cols v3"><span></span><span>本益比</span><span>淨值比</span><span>殖利率</span></div>',
          row: c => { const s = stock(c); return `<button type="button" class="row trio" data-open="${esc(c)}">${label(c)}${cell(s.pe > 0 ? s.pe : null, s.pe <= 15, has(s.pe) && s.pe.toFixed(1))}${cell(s.pb, s.pb <= 1.5, has(s.pb) && s.pb.toFixed(2))}${cell(s.dy > 0 ? s.dy : null, s.dy >= 4, has(s.dy) && s.dy.toFixed(1) + '%')}</button>`; }
        };
      }
    };

    function body() {
      const codes = data.lists[key] || [];
      if (!codes.length) return '<div class="card void"><b>這份名單今天沒有資料</b>來源還沒更新，晚點再看。</div>';
      const page = PAGES[key](codes), shown = open[key] ? codes : codes.slice(0, FIRST);
      return (page.hero ? `<div class="card" id="top">${page.hero}</div>` : '')
        + `<div class="card" id="list"><div class="sec"><b>名單</b><span>${page.note}</span></div>${page.cols || ''}${shown.map(page.row).join('')}${codes.length > shown.length ? `<button type="button" class="more" data-more>看全部 ${codes.length} 檔</button>` : ''}</div>`
        + `<div class="card rules"><h4>規則</h4>${RULES[key].map(r => `<div class="step"><i>${r.k}</i><div><b>${r.t}</b>${r.p ? `<p>${r.p}</p>` : ''}${r.li ? `<ul>${r.li.map(x => `<li>${x}</li>`).join('')}</ul>` : ''}</div></div>`).join('')}</div>`;
    }
    function when() {
      const d = data.at && new Date(data.at);
      return d && !isNaN(d) ? '更新 ' + d.toLocaleString('zh-TW', { timeZone: 'Asia/Taipei', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }) : '';
    }
    function pill() {
      const on = $('.pick [aria-pressed=true]'), bg = $('.pick>i');
      if (!on || !bg || !on.offsetWidth) return;
      bg.style.width = on.offsetWidth + 'px'; bg.style.height = on.offsetHeight + 'px'; bg.style.transform = `translate(${on.offsetLeft}px,${on.offsetTop}px)`;
    }
    function play(box) {
      if (!box || !moving()) return;
      const go = (n, frames, delay = 0, ms = BEAT) => n.animate(frames, { duration: ms, delay, easing: OUT, fill: 'backwards' });
      const inside = s => [...box.querySelectorAll(s)];
      inside('.slides [data-part]').slice(0, 4).forEach((n, i) => go(n, [{ strokeDasharray: `0 ${n.dataset.all}` }, { strokeDasharray: `${n.dataset.part} ${n.dataset.all}` }], i * 60));
      const bars = inside('[data-rise]');
      bars.forEach((n, i) => { n.style.transformBox = 'fill-box'; n.style.transformOrigin = 'bottom'; go(n, [{ transform: 'scaleY(0)' }, { transform: 'none' }], (BEAT - 420) * i / bars.length, 420); });
      inside('[data-draw]').forEach(n => go(n, [{ clipPath: 'inset(-9px 100% -9px 0)' }, { clipPath: 'inset(-9px -9px -9px 0)' }]));
      inside('[data-end]').forEach(n => go(n, [{ opacity: 0 }, { opacity: 1 }], BEAT - 280, 280));
      const coins = inside('[data-coin]');
      coins.forEach((n, i) => { n.style.transformBox = 'fill-box'; n.style.transformOrigin = 'center'; go(n, [{ transform: 'scale(0)' }, { transform: 'none' }], (BEAT - 280) * i / coins.length, 280); });
      inside('[data-grow]').forEach((n, i) => go(n, [{ transform: 'scaleX(0)' }, { transform: 'none' }], i * 120, 420));
    }
    function dots() {
      const box = $('.slides'); if (!box) return;
      let tick = 0;
      box.addEventListener('scroll', () => { if (tick) return; tick = requestAnimationFrame(() => { tick = 0; const at = Math.round(box.scrollLeft / box.clientWidth); $$('.dots i').forEach((n, i) => n.classList.toggle('on', i === at)); }); }, { passive: true });
    }
    function draw() {
      root.innerHTML = `<style>${CSS}</style><div class="pick" role="group" aria-label="看法"><i></i>${Object.keys(NAMES).map(k => `<button type="button" data-key="${k}" aria-pressed="${k === key}"><svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[k]}</svg>${NAMES[k]}</button>`).join('')}</div><div id="body">${body()}</div><div class="foot"><span>${when()}</span><button type="button" data-refresh>重新整理</button></div>`;
      pill(); dots(); play($('#top'));
    }
    new ResizeObserver(pill).observe(host);

    root.addEventListener('click', e => {
      const hit = s => e.target.closest && e.target.closest(s);
      let n;
      if ((n = hit('[data-key]'))) {
        if (n.dataset.key === key) return;
        const order = Object.keys(NAMES), way = order.indexOf(n.dataset.key) > order.indexOf(key) ? 1 : -1;
        key = n.dataset.key;
        $$('[data-key]').forEach(b => b.setAttribute('aria-pressed', b === n));
        pill(); $('#body').innerHTML = body(); dots(); play($('#top'));
        if (moving()) $('#body').animate([{ opacity: 0, transform: `translateX(${way * 14}px)` }, { opacity: 1, transform: 'none' }], { duration: 200, easing: OUT });
      } else if ((n = hit('[data-name]'))) {
        chosen[key] = n.dataset.name;
        const at = ($('.names') || {}).scrollLeft || 0, page = PAGES[key](data.lists[key]);
        $('#top').innerHTML = page.hero; $('.names').scrollLeft = at;
        const on = $('.names [aria-pressed=true]'), box = $('.names');
        if (on.offsetLeft < box.scrollLeft || on.offsetLeft + on.offsetWidth > box.scrollLeft + box.clientWidth) box.scrollLeft = on.offsetLeft - 40;
        play($('#top'));
      } else if (hit('[data-more]')) {
        open[key] = true;
        const page = PAGES[key](data.lists[key]), more = $('[data-more]');
        more.insertAdjacentHTML('beforebegin', data.lists[key].slice(FIRST).map(page.row).join('')); more.remove();
      } else if (hit('[data-refresh]')) load(!!data);
      else if ((n = hit('[data-open]'))) options.open(n.dataset.open);
    });

    function detail(box, code) {
      const inner = box.shadowRoot || box.attachShadow({ mode: 'open' }), s = stock(code), ok = data.passed[code];
      box.toggleAttribute('data-dark', dark());
      const half = s.px && s.px.length > 1 ? (s.px[s.px.length - 1] / s.px[0] - 1) * 100 : null;
      const check = (good, name, rule, value) => has(good) || good === true || good === false ? `<div class="check ${good ? '' : 'off'}"><i>${good ? '✓' : '✕'}</i><span>${name}<small>${rule}</small></span><b>${value}</b></div>` : '';
      const rows = [
        has(s.roe) ? check(s.roe >= 15, '賺錢', '股東每 100 元一年賺 15 元以上', s.roe.toFixed(1) + '%') : '',
        has(s.ret) ? check(s.ret > 0, '漲勢', `近${s.win || '半年'}有漲`, pct(s.ret)) : '',
        has(s.vol) && has(data.median) ? check(s.vol <= data.median, '穩定', `平常一天動不到 ${data.median.toFixed(1)}%`, s.vol.toFixed(1) + '%') : '',
        has(s.rev) ? check(s.rev >= 10, '營收', '今年累計成長 10% 以上', pct(s.rev)) : ''
      ].join(''), cheap = [
        has(s.pe) && s.pe > 0 ? check(s.pe <= 15, '本益比', '15 倍以下', s.pe.toFixed(1)) : '',
        has(s.pb) ? check(s.pb <= 1.5, '股價淨值比', '1.5 倍以下', s.pb.toFixed(2)) : '',
        has(s.dy) && s.dy > 0 ? check(s.dy >= 4, '殖利率', '4% 以上', s.dy.toFixed(1) + '%') : ''
      ].join('');
      let line = '';
      if (has(half)) {
        const lo = Math.min(...s.px), hi = Math.max(...s.px), y = v => 12 + (hi - v) / (hi - lo || 1) * 120, c = half >= 0 ? 'var(--up)' : 'var(--dn)';
        const d = 'M' + s.px.map((v, i) => (12 + i / (s.px.length - 1) * 334).toFixed(1) + ' ' + y(v).toFixed(1)).join('L');
        line = `<div class="card"><div class="hd"><h3><span class="${tone(half)}">${pct(half)}</span></h3><p>近半年 · 最高 ${price(hi)} · 最低 ${price(lo)}</p></div><div class="plot" style="padding:8px 0 14px"><svg viewBox="0 0 358 144" role="img" aria-label="近半年收盤走勢"><g data-draw><path d="${d}L346 144L12 144Z" fill="${c}" opacity=".09"/><path d="${d}" fill="none" stroke="${c}" stroke-width="2.6" stroke-linejoin="round"/></g><circle data-end cx="346" cy="${y(s.px[s.px.length - 1])}" r="4.5" fill="${c}"/></svg></div></div>`;
      }
      const on = Object.keys(NAMES).filter(k => (data.lists[k] || []).includes(code));
      inner.innerHTML = `<style>${CSS}</style><div style="display:flex;align-items:center;gap:16px;padding:6px 4px 16px">${ok ? rings(shares(data.lists['四因子複合'])[code], ok, 72, 6.5, 1.6) : ''}<div style="flex:1"><div style="font-size:24px;font-weight:700;line-height:1.3">${esc(s.name)}<small style="font-size:13px;font-weight:500;color:var(--faint);margin-left:8px">${esc(code)}</small></div><div style="color:var(--soft)">${esc(s.ind || '未分類')}</div></div>${has(s.close) ? `<div style="text-align:right"><b style="font-size:22px">${price(s.close)}</b><div style="font-size:12px;color:var(--faint)">最近收盤</div></div>` : ''}</div>`
        + line
        + (rows ? `<div class="card"><div class="sec"><b>${ok ? `四項過了 ${ok.filter(Boolean).length} 項` : '過了哪些門檻'}</b><span></span></div>${rows}</div>` : '')
        + (cheap ? `<div class="card"><div class="sec"><b>便不便宜</b><span></span></div>${cheap}</div>` : '')
        + ((s.rv || []).length > 1 ? `<div class="card" style="padding-bottom:14px"><div class="sec"><b>每月營收</b><span>和去年同月比</span></div>${revenueChart(s.rv)}</div>` : '')
        + (on.length ? `<div class="card"><div class="sec"><b>在這幾份名單上</b></div><div class="tags">${on.map(k => `<span>${NAMES[k]} 第 ${data.lists[k].indexOf(code) + 1}</span>`).join('')}</div></div>` : '')
        + `<a class="go" href="${esc(options.stockUrl(code))}">看完整個股資料</a>`;
      inner.querySelector('.go').addEventListener('click', e => { if (options.go) { e.preventDefault(); options.go(options.stockUrl(code)); } });
      if (ok && moving()) [...inner.querySelectorAll('[data-part]')].forEach(n => n.animate([{ strokeDasharray: `0 ${n.dataset.all}` }, { strokeDasharray: `${n.dataset.part} ${n.dataset.all}` }], { duration: BEAT, easing: OUT }));
      play(inner);
    }

    async function load(force) {
      if (busy || (data && !force)) return;
      busy = true;
      if (!data) root.innerHTML = `<style>${CSS}</style><div class="wait" style="height:100px"></div><div class="wait" style="height:300px"><p>讀取名單…</p></div><div class="wait" style="height:260px"></div>`;
      else { const b = $('[data-refresh]'); b.disabled = true; b.textContent = '更新中…'; }
      try {
        const r = await fetch(options.url(force), { credentials: 'same-origin', cache: 'no-store' });
        if (!r.ok) throw new Error(r.status === 401 || r.status === 403 ? '登入已過期，請重新開啟' : '伺服器忙，等一下再試');
        const got = await r.json();
        if (!got.ok || !got.view) throw new Error(got.error || '名單還沒準備好');
        data = got.view; draw();
      } catch (error) {
        if (data) { const b = $('[data-refresh]'); b.disabled = false; b.textContent = '沒更新到，再試一次'; }
        else {
          root.innerHTML = `<style>${CSS}</style><div class="card void"><b>名單沒有讀到</b>${esc(error instanceof TypeError ? '網路不穩，請再試一次' : error.message)}<br><button type="button" data-refresh>再試一次</button></div>`;
        }
      } finally { busy = false; if (options.done) options.done(); }
    }
    this.load = load; this.detail = detail;
  }
  window.StockBotStrategyLab = {
    mount(host, options) { let lab = labs.get(host); if (!lab) { lab = new Lab(host, options); labs.set(host, lab); } return lab; }
  };
})();
