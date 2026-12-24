/* 投資日記：買的時候寫一句理由，賣的時候拿出來跟結果對照。
 * 三個地方共用同一張黃便條：買進表單、持股面板、賣出完成的卡片 (交易紀錄點「對照」也開同一張)。
 * 便條和對照卡畫在 shadow root 裡，不受頁面樣式影響；顏色跟著目前風格的 --st-* 走。
 * 理由存在原本的備註欄，見 trade_journal.py。 */
(function () {
  'use strict';
  if (window.StockBotJournal) { window.StockBotJournal.bind(); return; }
  const OUT = 'cubic-bezier(.22,.8,.26,1)', POP = 'cubic-bezier(.2,1.2,.35,1)', DRAW = 900;
  const CHIPS = ['營收成長', '突破前高', '法人在買', '跌深了', '領股利', '長期看好'];
  const CSS = `
:host{display:block;font:15px/1.5 var(--st-font,system-ui);color:var(--st-ink);text-align:left;font-variant-numeric:tabular-nums;-webkit-tap-highlight-color:transparent}
*{box-sizing:border-box;min-width:0;margin:0}
button{font:inherit;color:inherit;border:0;background:none;padding:0;cursor:pointer;touch-action:manipulation}
button:focus-visible,input:focus-visible{outline:2px solid var(--st-accent);outline-offset:2px}
[hidden]{display:none!important}
.u{color:var(--st-up)}.d{color:var(--st-down)}
.note{position:relative;display:block;width:100%;text-align:left;padding:12px 14px 11px;background:#FFF1BF;color:#3F3312;border-radius:3px 3px 14px 3px;box-shadow:0 1px 1px rgba(60,45,0,.10),0 6px 14px -6px rgba(60,45,0,.28)}
.note:before{content:"";position:absolute;top:-6px;left:50%;width:46px;height:14px;margin-left:-23px;background:rgba(228,203,132,.72);transform:rotate(-2deg)}
.note:after{content:"";position:absolute;right:0;bottom:0;border:solid transparent;border-width:0 0 14px 14px;border-left-color:#E8D48F;border-top-left-radius:6px}
.note small{display:block;font-size:12px;color:#7D6A34}
.note p{font-size:16px;line-height:1.45;font-weight:600;overflow-wrap:anywhere;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:4;overflow:hidden}
.note p span{display:inline-block}.note p+small{margin-top:7px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:9px}
.chips button{min-height:38px;padding:0 13px;border-radius:19px;background:color-mix(in srgb,var(--st-ink) 6%,transparent);color:var(--st-ink-soft);font-size:14px;transition:background-color .12s ${OUT},color .12s ${OUT}}
.chips [aria-pressed=true]{background:#FFE48F;color:#3F3312;font-weight:700}`;

  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const phrase = s => esc(s).replace(/[^、]+、?/g, '<span>$&</span>'); // 換行時不把一個詞切成兩半
  const calm = matchMedia('(prefers-reduced-motion:reduce)');
  const masked = () => window.__stockbotHomePrivacyMasked === true;
  const md = d => d ? +d.slice(5, 7) + '/' + +d.slice(8, 10) : '';
  const px = v => Number(v).toLocaleString('en-US', {maximumFractionDigits: v >= 1000 ? 0 : 2});
  const sign = (v, n = 0) => (v > 0 ? '+' : '') + Number(v).toLocaleString('en-US', {maximumFractionDigits: n, minimumFractionDigits: n});
  const paint = (host, html) => { const root = host.shadowRoot || host.attachShadow({mode: 'open'}); root.innerHTML = `<style>${CSS}</style>${html}`; return root; };
  const move = (node, frames, ms, ease, delay = 0) => { if (node && node.animate && !calm.matches) node.animate(frames, {duration: ms, easing: ease, delay, fill: 'backwards'}); };
  const drop = (node, tilt, delay) => move(node, [{transform: `translateY(-22px) rotate(${tilt * -3}deg) scale(1.06)`, opacity: 0}, {transform: `rotate(${tilt}deg)`, opacity: 1}], 420, POP, delay);

  function token() { try { return new URLSearchParams(location.search).get('t') || localStorage.getItem('stockbot_web_token') || ''; } catch (e) { return ''; } }
  function call(name, data, post) {
    const body = new URLSearchParams(data), t = token();
    if (post) ['csrf_token', 'csrf_auth_token'].forEach(key => { const input = document.querySelector(`#portfolio-v2 input[name="${key}"]`); if (input) body.set(key, input.value); });
    const url = '/web/api/journal/' + name + '?' + (post ? (t ? 't=' + encodeURIComponent(t) : '') : body + (t ? '&t=' + encodeURIComponent(t) : ''));
    return fetch(url, {method: post ? 'POST' : 'GET', body: post ? body : undefined, credentials: 'same-origin', cache: 'no-store'}).then(r => r.json());
  }

  /* 快選：點一下加進那句話，再點一下拿掉；自己打的字不動。 */
  function chips(box, input) {
    const words = () => input.value.split('、').map(s => s.trim()).filter(Boolean);
    const sync = () => box.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(words().includes(b.textContent))));
    box.innerHTML = CHIPS.map(c => `<button type="button" aria-pressed="false">${c}</button>`).join('');
    box.addEventListener('click', e => {
      const b = e.target.closest('button'); if (!b) return;
      const now = words(), at = now.indexOf(b.textContent);
      if (at < 0) now.push(b.textContent); else now.splice(at, 1);
      input.value = now.join('、').slice(0, input.maxLength > 0 ? input.maxLength : 200); sync();
      move(b, [{transform: 'scale(.92)'}, {transform: 'none'}], 200, POP);
    });
    input.addEventListener('input', sync); sync();
  }

  /* ── 持股面板上的便條 ── */
  function strip(host) {
    let data; try { data = JSON.parse(host.dataset.tjStrip); } catch (e) { return; }
    const lots = data.lots || [], css = `<style>
.empty{display:flex;align-items:center;gap:7px;min-height:44px;color:var(--st-ink-soft);font-size:14px}.empty i{width:20px;height:20px;border-radius:2px 2px 7px 2px;background:#FFE48F;color:#6B561A;font:700 15px/20px system-ui;text-align:center}
.wrap{padding:8px 2px 3px}.edit input{width:100%;height:46px;margin-top:4px;padding:0 12px;border:1.5px solid #E8CF7C;border-radius:10px;background:#FFF9E3;color:#3F3312;font:600 16px var(--st-font,system-ui)}
.edit label{font-size:13px;color:var(--st-ink-soft)}.go{display:flex;gap:8px;margin-top:11px}.go button{flex:1;min-height:44px;border-radius:12px;font-weight:700;background:color-mix(in srgb,var(--st-ink) 6%,transparent)}.go .save{background:var(--st-accent);color:var(--st-on-accent,#fff)}.err{font-size:13px;color:var(--st-ink-soft);margin-top:6px}
.all{display:grid;gap:12px;padding-top:12px}</style>`;
    function groups() {
      const seen = new Map();
      lots.forEach(l => { const k = l.text; if (k) { if (!seen.has(k)) seen.set(k, []); seen.get(k).push(l); } });
      return [...seen].map(([text, of]) => ({text, of})).reverse();
    }
    const blank = () => lots.filter(l => !l.text);
    const when = of => { const d = [...new Set(of.map(l => md(l.date)).filter(Boolean))]; return d.length ? (d.length > 2 ? d[0] + ' 等 ' + d.length + ' 天買的' : d.join('、') + ' 買的') : '當初買的時候'; };
    const slip = (g, i, more) => `<button type="button" class="note" data-i="${i}"><small>${esc(when(g.of))}，因為</small><p>${phrase(g.text)}</p>${more ? `<small>還有 ${more} 張便條</small>` : ''}</button>`;
    function show(open, fresh) {
      const list = groups(), rest = list.length - 1, none = blank();
      const add = `<button type="button" class="empty" data-add><i aria-hidden="true">＋</i>${list.length ? `有 ${none.length} 筆沒寫，補一句` : '記一句當初為什麼買'}</button>`;
      const root = paint(host, css + (!list.length ? add : open
        ? `<div class="wrap all">${list.map((g, i) => slip(g, i)).join('')}</div>${none.length ? add : ''}`
        : `<div class="wrap">${slip(list[0], 0, rest)}</div>`));
      root.querySelectorAll('.note').forEach((n, i) => { n.onclick = () => (!open && (rest || none.length) ? show(true, true) : edit(list[+n.dataset.i].of, list[+n.dataset.i].text)); if (fresh) drop(n, 0, i * 60); });
      const plus = root.querySelector('[data-add]'); if (plus) plus.onclick = () => edit(none, '');
    }
    function edit(of, text) {
      const root = paint(host, css + `<div class="wrap edit"><label for="w">${esc(when(of))}，因為</label><input id="w" maxlength="200" enterkeyhint="done" autocomplete="off" placeholder="一句話就好"><div class="chips"></div><p class="err" role="status" hidden></p><div class="go"><button type="button" class="back">取消</button><button type="button" class="save">貼上</button></div></div>`);
      const input = root.querySelector('input'), err = root.querySelector('.err'), save = root.querySelector('.save');
      input.value = text; chips(root.querySelector('.chips'), input);
      if (text) input.focus({preventScroll: true});
      root.querySelector('.back').onclick = () => show(false);
      input.onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); save.click(); } };
      save.onclick = () => {
        save.disabled = true; save.textContent = '貼上中…';
        call('reason', {ids: of.map(l => l.id).join(','), text: input.value}, true).then(r => {
          if (!r.ok) throw new Error(r.note || '');
          of.forEach(l => { l.text = r.text; });
          host.dataset.tjStrip = JSON.stringify(data);
          document.dispatchEvent(new CustomEvent('stockbot:positionschanged'));
          show(false, true);
        }).catch(e => { save.disabled = false; save.textContent = '貼上'; err.hidden = false; err.textContent = (e && /[\u4e00-\u9fff]/.test(e.message) && e.message) || '暫時存不起來，請再試一次'; });
      };
    }
    show(false);
  }

  /* ── 對照卡 ── */
  const REVIEW = `<style>
.top{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:14px;align-items:center;padding:8px 2px 0}
.top.solo{grid-template-columns:auto;justify-content:center}
.note{transform:rotate(-1.6deg);transform-origin:50% 0}
.seal{justify-self:end;min-width:112px;padding:9px 11px 8px;text-align:center;border:3px solid currentColor;border-radius:12px;transform:rotate(5deg);box-shadow:inset 0 0 0 2px var(--st-surface,#fff),inset 0 0 0 3px currentColor}
.seal b{display:block;font:800 25px/1.1 var(--st-num-font,inherit);letter-spacing:-.02em;white-space:nowrap}.seal small{display:block;margin-top:3px;font-size:13px;font-weight:700;white-space:nowrap}
.seal.flat{color:var(--st-ink-soft)}
svg{display:block;width:100%;height:178px;overflow:visible}text{font:12px var(--st-num-font,system-ui);fill:var(--st-ink-soft)}
.line{fill:none;stroke-width:2.4;stroke-linejoin:round;stroke-linecap:round}.thread{fill:none;stroke:var(--st-ink-faint);stroke-width:1.2;stroke-dasharray:2 4;stroke-linecap:round}.base{stroke:var(--st-ink-faint);stroke-width:1;stroke-dasharray:4 4}
.ends{display:flex;justify-content:space-between;align-items:baseline;gap:8px;font-size:13px;color:var(--st-ink-soft)}.ends b{display:block;color:var(--st-ink);font-size:16px;font-family:var(--st-num-font,inherit)}.ends>:last-child{text-align:right}.ends>:nth-child(2){text-align:center;font-size:12.5px}
.judge{margin-top:15px;padding-top:13px;border-top:1px solid var(--st-sep,var(--st-line))}.judge h3{font-size:15px;font-weight:700}
.pick{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:9px}.pick button{min-height:46px;border-radius:12px;background:color-mix(in srgb,var(--st-ink) 6%,transparent);font-weight:600;transition:background-color .2s ${OUT},opacity .2s ${OUT}}
.pick.done button:not([aria-pressed=true]){opacity:.45}.pick [aria-pressed=true]{background:#FFE48F;color:#3F3312;font-weight:800}
.say{margin-top:12px;font-size:16px;font-weight:700}.dots{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}.dots i{width:16px;height:16px;border-radius:2px 2px 6px 2px;background:#FFD968}.dots .no{background:none;box-shadow:inset 0 0 0 1.5px var(--st-ink-faint)}.dots .unsure{background:color-mix(in srgb,var(--st-ink) 16%,transparent)}
.sum{margin-top:6px;font-size:13px;color:var(--st-ink-soft)}</style>`;
  const SAY = {yes: ['想對了，也賺到了。', '想對了，但這次還是賠。'], no: ['沒照想的走，還是賺了。', '這次想錯了，記下來。'], unsure: ['說不準也沒關係，先記著。', '說不準也沒關係，先記著。']};

  function review(host, d) {
    const gain = d.pl == null ? d.price - d.cost : d.pl, tone = gain > 0 ? 'u' : gain < 0 ? 'd' : 'flat', color = gain > 0 ? 'var(--st-up)' : gain < 0 ? 'var(--st-down)' : 'var(--st-ink-soft)';
    const pct = d.pct == null ? (d.price / d.cost - 1) * 100 : d.pct, why = d.reasons || [];
    const seal = `<div class="seal ${tone}"><b data-pct>${sign(pct, 1)}%</b><small>${d.pl == null ? (gain >= 0 ? '賺' : '賠') : masked() ? '******' : (gain >= 0 ? '賺 ' : '賠 ') + px(Math.abs(Math.round(d.pl)))}</small></div>`;
    const root = paint(host, REVIEW + `<div class="top${why.length ? '' : ' solo'}">${why.length ? `<div class="note">${why.slice(0, 2).map(r => `<small>${md(r.date)} 你寫的</small><p>${phrase(r.text)}</p>`).join('')}${why.length > 2 ? `<small>還有 ${why.length - 2} 句</small>` : ''}</div>` : ''}${seal}</div>
<svg role="img" aria-label="從買進到賣出的股價"></svg>
<div class="ends"><span>${d.buys.length > 1 ? '均價' : (d.buys[0] ? md(d.buys[0].date) + ' ' : '') + '買'}<b>${masked() ? '******' : px(d.cost)}</b></span><span>${d.days ? '抱了 ' + d.days + ' 天' : ''}${d.why_sell ? '<br>' + esc(d.why_sell) : ''}</span><span>${md(d.sold_on)} 賣<b>${px(d.price)}</b></span></div>
${why.length ? '<div class="judge"><h3>當初想的，後來發生了嗎？</h3><div class="pick" role="group"><button type="button" data-v="yes">有</button><button type="button" data-v="no">沒有</button><button type="button" data-v="unsure">說不準</button></div><div data-after hidden><p class="say" role="status"></p><div class="dots" aria-hidden="true"></div><p class="sum"></p></div></div>' : ''}`);
    drop(root.querySelector('.note'), -1.6, 60);
    const sealed = root.querySelector('.seal');
    if (!calm.matches) sealed.style.opacity = 0;
    const go = points => { if (host.isConnected) chart(root, d, points, color, () => {
      sealed.style.opacity = '';
      move(sealed, [{transform: 'rotate(-4deg) scale(1.9)', opacity: 0}, {transform: 'rotate(5deg) scale(.96)', opacity: 1, offset: .7}, {transform: 'rotate(5deg) scale(1)', opacity: 1}], 280, OUT);
    }); };
    const start = d.buys[0], wait = new Promise(done => setTimeout(done, 4000, {}));
    if (start) Promise.race([call('path', {code: d.code, from: start.date, to: d.sold_on, cost: start.price}).catch(() => ({})), wait]).then(r => go(r.path || []));
    else go([]);
    if (why.length) judge(root, d, gain);
  }

  function chart(root, d, points, color, arrived) {
    const svg = root.querySelector('svg'), W = svg.clientWidth || 316, H = 178, L = 7, R = W - 7, up = 34, bot = H - 28;
    const at = s => Date.parse(s + 'T00:00:00Z') / 864e5, buys = d.buys.length ? d.buys : [{date: d.sold_on, price: d.cost}];
    const t0 = at(buys[0].date), t1 = Math.max(t0 + 1, at(d.sold_on)), known = points.filter(p => at(p[0]) > t0 && at(p[0]) < t1);
    const line = [[t0, buys[0].price], ...known.map(p => [at(p[0]), p[1]]), [t1, d.price]];
    const far = known.length ? at(known[0][0]) - t0 > 12 : true;
    const vals = line.map(p => p[1]).concat(d.cost, buys.map(b => b.price)), hi = Math.max(...vals), lo = Math.min(...vals), span = hi - lo || 1;
    const x = t => L + (t - t0) / (t1 - t0) * (R - L), y = v => up + (hi - v) / span * (bot - up), xy = line.map(p => [x(p[0]), y(p[1])]);
    const seg = list => list.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(''), base = y(d.cost), end = xy[xy.length - 1];
    const body = known.length ? (far ? xy.slice(1) : xy) : [], gap = far ? xy.slice(0, 2) : [];
    const area = body.length ? seg(body) + `L${body[body.length - 1][0]} ${base}L${body[0][0]} ${base}Z` : '';
    /* 途中最高、最低：只有一次買進時才算得準，太靠近頭尾就不標 */
    let marks = '';
    if (d.buys.length === 1 && known.length > 6) [[Math.max, -9, 'st-up'], [Math.min, 17, 'st-down']].forEach(([pick, dy, c]) => {
      const v = pick(...known.map(p => p[1])), i = line.findIndex((p, n) => n && p[1] === v), p = xy[i], change = (v / d.cost - 1) * 100;
      if (p[0] < W * .1 || p[0] > W * .9 || Math.abs(v - d.price) < span * .12 || Math.abs(v - buys[0].price) < span * .12) return;
      marks += `<g><circle cx="${p[0]}" cy="${p[1]}" r="3.4" fill="var(--st-surface,#fff)" stroke="var(--${c})" stroke-width="2"/><text x="${Math.max(44, Math.min(W - 44, p[0]))}" y="${p[1] + dy}" text-anchor="middle">${dy < 0 ? '最高' : '最低'} ${sign(change, 0)}%</text></g>`;
    });
    const top = root.querySelector('.note') ? `<path class="thread" data-thread d="M${xy[0][0]} ${xy[0][1] - 7}C${xy[0][0]} ${xy[0][1] - 30} 26 28 26 4"/>` : '';
    svg.innerHTML = `<defs><clipPath id="go"><rect x="-6" y="-20" width="${W + 12}" height="${H + 40}"/></clipPath><clipPath id="hi"><rect x="0" y="-20" width="${W}" height="${base + 20}"/></clipPath><clipPath id="lo"><rect x="0" y="${base}" width="${W}" height="${H}"/></clipPath></defs>
<line class="base" x1="${L}" x2="${R}" y1="${base}" y2="${base}"/>${top}<g clip-path="url(#go)"><g clip-path="url(#hi)"><path d="${area}" fill="var(--st-up)" opacity=".13"/></g><g clip-path="url(#lo)"><path d="${area}" fill="var(--st-down)" opacity=".13"/></g>
${gap.length ? `<path class="line" d="${seg(gap)}" stroke="${color}" stroke-dasharray="1 7"/>` : ''}<path class="line" d="${seg(body)}" stroke="${color}"/></g>
<g data-marks>${marks}</g>${buys.map(b => `<circle cx="${x(at(b.date))}" cy="${y(b.price)}" r="4.6" fill="#FFD968" stroke="#8A6B12" stroke-width="1.6"/>`).join('')}
<circle data-tip r="5.5" cx="${end[0]}" cy="${end[1]}" fill="${color}" stroke="var(--st-surface,#fff)" stroke-width="2"/>${known.length ? '' : `<text x="${W / 2}" y="${H - 6}" text-anchor="middle">中間的股價找不到，只連頭尾</text>`}`;
    if (calm.matches) { arrived(); return; }
    const clip = svg.querySelector('#go rect'), tip = svg.querySelector('[data-tip]'), high = svg.querySelector('[data-marks]');
    move(svg.querySelector('[data-thread]'), [{opacity: 0}, {opacity: 1}], 280, OUT, 200);
    high.style.opacity = 0;
    let from = 0, seen = false;
    const finish = () => { if (seen) return; seen = true; clip.setAttribute('width', W + 12); tip.setAttribute('cx', end[0]); tip.setAttribute('cy', end[1]); high.style.opacity = ''; move(high, [{opacity: 0}, {opacity: 1}], 280, OUT); arrived(); };
    const step = now => {
      if (seen) return;
      from = from || now + 260;
      const k = Math.max(0, Math.min(1, (now - from) / DRAW)), e = k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2, cx = xy[0][0] + (end[0] - xy[0][0]) * e;
      let i = 1; while (i < xy.length - 1 && xy[i][0] < cx) i++;
      const a = xy[i - 1], b = xy[i], f = b[0] > a[0] ? (cx - a[0]) / (b[0] - a[0]) : 1;
      clip.setAttribute('width', Math.max(0, cx + 6)); tip.setAttribute('cx', cx); tip.setAttribute('cy', a[1] + (b[1] - a[1]) * Math.min(1, f));
      if (k < 1) requestAnimationFrame(step); else finish();
    };
    requestAnimationFrame(step);
    setTimeout(finish, DRAW + 900); // 切到別的 App 時畫面不會更新，時間到就直接給結果
  }

  function judge(root, d, gain) {
    const pick = root.querySelector('.pick'), after = root.querySelector('[data-after]');
    const mark = v => { pick.classList.toggle('done', !!v); pick.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === v))); };
    const tell = v => { root.querySelector('.say').textContent = SAY[v][gain >= 0 ? 0 : 1]; };
    mark(d.verdict);
    if (d.verdict) { tell(d.verdict); after.hidden = false; }
    pick.onclick = e => {
      const b = e.target.closest('button'); if (!b || pick.dataset.busy) return;
      const before = d.verdict; pick.dataset.busy = 1; mark(b.dataset.v); move(b, [{transform: 'scale(.94)'}, {transform: 'none'}], 280, POP);
      call('verdict', {code: d.code, date: d.sold_on, price: d.price, verdict: b.dataset.v}, true).then(r => {
        if (!r.ok) throw 0;
        d.verdict = b.dataset.v; tell(d.verdict);
        const all = r.tally || [], hit = all.filter(v => v === 'yes').length, shown = all.slice(-30);
        root.querySelector('.dots').innerHTML = shown.map(v => `<i class="${v}"></i>`).join('');
        root.querySelector('.sum').textContent = all.length > 1 ? `寫過理由的 ${all.length} 次賣出，想對 ${hit} 次` : '這是你對照的第一張便條';
        if (after.hidden) { if (window.StockBotMotion) StockBotMotion.reveal(after, true); else after.hidden = false; }
        drop(root.querySelector('.dots i:last-child'), 0, 120);
      }).catch(() => { d.verdict = before; mark(before); root.querySelector('.say').textContent = '暫時存不起來，請再點一次'; after.hidden = false; })
        .finally(() => { delete pick.dataset.busy; });
    };
  }

  /* ── 接到記帳完成的卡片 ── */
  function reveal(node, show) { if (window.StockBotMotion) StockBotMotion.reveal(node, show); else node.hidden = !show; }
  function insert(card) {
    const host = document.createElement('div'), title = card.querySelector('h2');
    host.hidden = true; host.style.margin = '14px 0 4px'; title.after(host); return host;
  }
  function completed(card, form, isBuy) {
    if (isBuy) {
      const words = ((form.querySelector('[name="position_note"]') || {}).value || '').trim(); if (!words) return;
      const date = (form.querySelector('[name="bought_on"]') || {}).value;
      const host = insert(card);
      const root = paint(host, `<style>.note{width:auto;max-width:270px;margin:10px auto 6px;transform:rotate(-1.6deg)}.tip{font-size:13px;color:var(--st-ink-soft);text-align:center;margin-top:12px}</style><div class="note"><small>${date ? md(date) + ' ' : '今天'}買，因為</small><p>${phrase(words)}</p></div><p class="tip">賣的時候，會拿出來跟結果對照</p>`);
      host.hidden = false; drop(root.querySelector('.note'), -1.6, 200);
      return;
    }
    const holder = form.closest('[data-position-code]'), code = (form.querySelector('[name="code"]') || {}).value || (holder && holder.dataset.positionCode);
    if (!code) return;
    call('review', {code}).then(r => {
      if (!r.review || !card.isConnected) return;
      const host = insert(card);
      ['.trade-completion-mark', 'p:not(.trade-completion-state)'].forEach(s => { const n = card.querySelector(s); if (n) reveal(n, false); });
      card.querySelector('h2').textContent = '賣出 ' + r.review.name;
      host.hidden = false; review(host, r.review); host.hidden = true; reveal(host, true);
    }).catch(() => { /* 對照卡讀不到時，記帳完成的訊息照舊 */ });
  }

  /* 交易紀錄裡的「對照」：再打開一次同一張卡 */
  function reopen(button) {
    button.disabled = true;
    call('review', {code: button.dataset.tjCode, date: button.dataset.tjDate, price: button.dataset.tjPrice}).then(r => {
      if (!r.review) throw 0;
      const card = document.createElement('dialog'); card.className = 'trade-completion-dialog'; card.setAttribute('aria-label', '當初的理由和結果');
      card.innerHTML = '<section class="p2-trade-result success"><h2></h2><button type="button" class="trade-completion-close">關閉</button></section>';
      card.querySelector('h2').textContent = '賣出 ' + r.review.name;
      const host = insert(card), close = card.querySelector('button');
      close.onclick = () => { if (window.StockBotMotion) StockBotMotion.close(card); else card.close(); };
      card.addEventListener('close', () => { card.remove(); if (button.isConnected) button.focus({preventScroll: true}); }, {once: true});
      document.body.append(card); if (window.StockBotMotion) StockBotMotion.attach(card);
      host.hidden = false; card.showModal(); close.focus({preventScroll: true}); review(host, r.review);
    }).catch(() => { if (window.StockBotUI) window.StockBotUI.notify('暫時讀不到，請再點一次。', 'error'); }).finally(() => { button.disabled = false; });
  }

  function bind() {
    document.querySelectorAll('[data-tj-strip]').forEach(host => { if (!host.shadowRoot) strip(host); });
    document.querySelectorAll('[data-tj-chips]').forEach(host => {
      const input = host.parentElement.querySelector('input'); if (host.shadowRoot || !input) return;
      chips(paint(host, '<div class="chips"></div>').querySelector('.chips'), input);
    });
  }
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('[data-tj-code]'); if (b) reopen(b); });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind, {once: true}); else bind();
  ['stockbot:page-ready', 'stockbot:pagecontentready', 'stockbot:noticesready'].forEach(name => document.addEventListener(name, bind));
  window.StockBotJournal = {bind, completed};
})();
