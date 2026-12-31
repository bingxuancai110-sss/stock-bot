/* 持股頁的「庫存／自選股」、自選股群組、買法占比，和選股頁的「一鍵匯入自選股」。
 * 資料與規則見 watch_groups.py。畫在 shadow root 裡，不受頁面樣式影響；顏色跟著目前風格的 --st-*。 */
(function () {
  'use strict';
  if (window.StockBotWatch) { window.StockBotWatch.bind(); return; }
  const OUT = 'cubic-bezier(.22,.8,.26,1)', POP = 'cubic-bezier(.2,1.2,.35,1)';
  const SOURCES = {week: '每週換', month: '每月換'};
  const CSS = `
:host{display:block;font:15px/1.45 var(--st-font,system-ui);color:var(--st-ink);text-align:left;font-variant-numeric:tabular-nums;-webkit-tap-highlight-color:transparent}
/* 外框自己收起來時也要真的收：:host 的 display 會蓋過瀏覽器內建的 hidden */
:host([hidden]){display:none!important}
*{box-sizing:border-box;min-width:0;margin:0}[hidden]{display:none!important}
button{font:inherit;color:inherit;border:0;background:none;padding:0;cursor:pointer;touch-action:manipulation}
button:focus-visible,input:focus-visible{outline:2px solid var(--st-accent);outline-offset:2px}
.up,.u{color:var(--st-up)}.down,.d{color:var(--st-down)}.flat{color:var(--st-ink-faint)}
.seg{position:relative;display:grid;grid-template-columns:1fr 1fr;margin:2px 16px 12px;padding:4px;border-radius:14px;background:color-mix(in srgb,var(--st-ink) 8%,transparent)}
.seg i{position:absolute;top:4px;bottom:4px;left:4px;width:calc(50% - 4px);border-radius:11px;background:var(--st-accent);transition:transform .28s ${OUT}}.seg.w i{transform:translateX(100%)}
.seg button{position:relative;height:38px;font-weight:700;color:var(--st-ink-soft);transition:color .2s ${OUT}}.seg [aria-selected=true]{color:var(--st-on-accent)}
.gs{display:flex;gap:8px;padding:0 16px 12px;overflow-x:auto;scrollbar-width:none}.gs::-webkit-scrollbar{display:none}
.gs button{flex:none;height:36px;padding:0 14px;border-radius:18px;background:var(--st-surface);color:var(--st-ink-soft);font-size:14px;font-weight:600;white-space:nowrap}
.gs [aria-pressed=true]{background:color-mix(in srgb,#2F7DB5 20%,var(--st-surface));color:var(--st-ink);box-shadow:inset 0 0 0 1.5px #2F7DB5}.gs .new{color:var(--st-accent)}
.card{background:var(--st-surface);border-top:1px solid var(--st-line);border-bottom:1px solid var(--st-line)}
.cap{display:flex;justify-content:space-between;gap:10px;padding:10px 16px;font-size:13px;color:var(--st-ink-faint)}.cap button{color:var(--st-accent);font-weight:600;padding:4px 0 4px 12px;margin:-4px 0;white-space:nowrap}
.row{display:grid;grid-template-columns:minmax(0,1fr) 84px 74px;gap:10px;align-items:center;min-height:62px;padding:8px 16px;border-top:1px solid var(--st-line);background:var(--st-surface)}
.row .go{text-align:left}.row b{display:block;font-size:15.5px;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.row small{display:block;margin-top:2px;font-size:12px;color:var(--st-ink-faint);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.px{text-align:right}.px data{display:block;font-size:15.5px;font-weight:700}.px small{color:inherit}.px[data-lim=up],.px[data-lim=down]{justify-self:end;padding:3px 7px;border-radius:7px;color:#fff;background:#B3141D}.px[data-lim=down]{background:#006414}.px[data-lim=up] *,.px[data-lim=down] *{color:#fff}
.act{justify-self:end;min-height:36px;width:74px;border-radius:11px;font-size:13.5px;font-weight:700;background:color-mix(in srgb,#2F7DB5 15%,transparent);color:var(--st-accent)}.act.held{background:none;color:var(--st-ink-faint);font-weight:600}.act.due{background:#0B8F55;color:#fff}
.news{margin:0 16px 12px;padding:13px 14px;border-radius:14px;background:color-mix(in srgb,#2F7DB5 13%,var(--st-surface))}.news b{display:block;font-size:16px}.news p{margin-top:3px;font-size:14px;color:var(--st-ink-soft)}
.big{display:block;width:100%;min-height:46px;margin-top:11px;border-radius:13px;background:var(--st-accent);color:var(--st-on-accent);font-weight:700;font-size:16px}.big[disabled]{opacity:.55}.warn{background:none;color:var(--st-ink-soft);font-weight:600;font-size:14px;margin-top:4px}
.empty{padding:34px 20px;text-align:center;color:var(--st-ink-soft)}.wait i{height:15px;border-radius:7px;background:var(--st-line)}.wait i:first-child{width:46%}@media(prefers-reduced-motion:no-preference){.wait i{animation:wait 1.1s ease-in-out infinite alternate}@keyframes wait{to{opacity:.4}}}.foot{padding:12px 16px 4px;font-size:13px;line-height:1.6;color:var(--st-ink-faint)}
.mix{padding:6px 10px 8px;background:var(--st-surface);border-bottom:1px solid var(--st-line)}.ms{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:4px}
.ms{position:relative}.ms>i{position:absolute;inset:0 auto 0 0;width:calc((100% - 8px)/3);border-radius:12px;background:color-mix(in srgb,#2F7DB5 16%,transparent);transform:translateX(calc(var(--at,0)*(100% + 4px)));transition:transform .42s ${OUT},opacity .2s ${OUT}}
.m{position:relative;padding:7px 6px 8px;border-radius:12px;text-align:left}.m small{display:block;font-size:12.5px;color:var(--st-ink-soft);transition:color .2s ${OUT}}.m[aria-pressed=true] small{color:var(--st-ink);font-weight:700}
.m b{display:block;font-size:19px;line-height:1.3;transform-origin:0 60%}.m em{display:block;font-style:normal;font-size:13px;font-weight:600}
.more{overflow:hidden;font-size:13px;color:var(--st-ink-soft)}.more p{padding:7px 6px 0}
.m,.act,.big,.gs button,.tag button{transition:transform .12s ${OUT},background-color .2s ${OUT},color .2s ${OUT}}.m:active,.act:active,.gs button:active,.tag button:active{transform:scale(.94)}.big:active{transform:scale(.97)}
.ask{overflow:hidden;padding:13px 16px 14px;background:color-mix(in srgb,#2F7DB5 13%,var(--st-surface));border-bottom:1px solid var(--st-line)}.ask b{display:block;font-size:16px}.ask p{margin-top:8px;font-size:13px;color:var(--st-ink-soft)}
.who{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}.who button{height:36px;padding:0 13px;border-radius:18px;font-size:14.5px;font-weight:700;background:none;color:var(--st-ink-faint);box-shadow:inset 0 0 0 1.5px var(--st-line);text-decoration:line-through;transition:transform .12s ${OUT}}.who button:active{transform:scale(.94)}.who [aria-pressed=true]{background:var(--st-surface);color:var(--st-ink);box-shadow:inset 0 0 0 1.5px #2F7DB5;text-decoration:none}
.yes{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:8px}.yes .big{margin-top:12px}.yes .warn{font-size:15px}
.tag{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:12px 0 2px;font-size:14px;color:var(--st-ink-soft)}.tag button{height:36px;padding:0 12px;border-radius:18px;background:color-mix(in srgb,var(--st-ink) 7%,transparent);font-weight:600;font-size:14px}.tag [aria-pressed=true]{background:var(--st-accent);color:var(--st-on-accent)}
dialog{position:fixed;inset:auto 0 0;width:100%;max-width:560px;max-height:88dvh;margin:0 auto;padding:10px 18px calc(18px + env(safe-area-inset-bottom,0px));border:0;border-radius:22px 22px 0 0;background:var(--st-surface);color:var(--st-ink);overflow:auto}dialog::backdrop{background:rgba(12,28,44,.45)}
@media(prefers-reduced-motion:no-preference){dialog[open]{animation:in .28s ${OUT}}@keyframes in{from{transform:translateY(100%)}}}
.grab{height:20px;margin-top:-6px}.grab:before{content:"";display:block;width:38px;height:4px;margin:0 auto;border-radius:2px;background:var(--st-line)}
h3{font-size:19px;outline:none;margin-bottom:12px}input[type=text]{width:100%;height:46px;padding:0 13px;border:1px solid var(--st-line);border-radius:12px;background:transparent;color:inherit;font-size:16px;line-height:1.2;font-family:inherit}
.addrow{display:grid;grid-template-columns:1fr 74px;gap:8px;margin-top:10px}.addrow button{border-radius:12px;background:color-mix(in srgb,#2F7DB5 16%,transparent);color:var(--st-accent);font-weight:700}
.pick{display:flex;align-items:center;gap:11px;min-height:46px;border-top:1px solid var(--st-line);font-weight:600}.pick input{width:21px;height:21px;accent-color:#1C5A86}.pick small{color:var(--st-ink-faint);font-weight:500}.picks{margin-top:12px}.err{min-height:20px;margin-top:8px;font-size:14px;color:var(--st-up)}`;

  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const calm = matchMedia('(prefers-reduced-motion:reduce)');
  const masked = () => window.__stockbotHomePrivacyMasked === true;
  const px = v => v == null ? '—' : v >= 1000 ? Math.round(v).toLocaleString('en-US') : v.toLocaleString('en-US', {minimumFractionDigits: v < 100 ? 2 : 0, maximumFractionDigits: v < 100 ? 2 : 1});
  const tone = v => v > 0.004 ? 'up' : v < -0.004 ? 'down' : 'flat';
  const pct = (v, n = 1) => (v > 0 ? '+' : '') + v.toFixed(n) + '%';
  const move = (node, frames, ms, ease = OUT, delay = 0) => node && node.animate && !calm.matches ? node.animate(frames, {duration: ms, easing: ease, delay, fill: 'backwards'}).finished.catch(() => 0) : Promise.resolve();
  const paint = host => host.shadowRoot || host.attachShadow({mode: 'open'});
  const names = codes => codes.slice(0, 3).map(c => (data.stocks[c] || {}).n || c).join('、') + (codes.length > 3 ? ` 等 ${codes.length} 檔` : '');
  let data = null, chosen = '', busy = false, filter = '*';

  function token() { try { return new URLSearchParams(location.search).get('t') || localStorage.getItem('stockbot_web_token') || ''; } catch (e) { return ''; } }
  const link = path => { const t = token(); return t ? path + (path.includes('?') ? '&' : '?') + 't=' + encodeURIComponent(t) : path; };
  function read(res) { return res.json().catch(() => ({})).then(d => { if (!res.ok || !d.ok) throw new Error(d.note || '暫時連不上，再試一次'); return d; }); }
  const load = () => fetch(link('/web/api/watch'), {credentials: 'same-origin', cache: 'no-store'}).then(read);
  function csrf() { const input = document.querySelector('input[name="csrf_token"]'); return data ? Promise.resolve(data.csrf) : input ? Promise.resolve(input.value) : load().then(d => d.csrf); }
  const send = form => csrf().then(key => fetch(link('/web/api/watch'), {method: 'POST', credentials: 'same-origin', body: new URLSearchParams({csrf_token: key, ...form})})).then(read);
  /* 換頁要讓外層程式接手，連結得在一般的頁面裡 */
  function visit(path) { const a = document.createElement('a'); a.href = link(path); a.dataset.appNav = '1'; a.hidden = true; (document.getElementById('app-page-content') || document.body).appendChild(a); a.click(); a.remove(); }

  const app = () => document.getElementById('portfolio-v2');
  const current = () => data && data.groups.find(g => g.id === chosen);

  /* ── 上面的切換 ── */
  /* 記在網址上：看完個股按返回，還是停在同一組 */
  function remember(watch) {
    const url = new URL(location.href);
    if (watch) { url.searchParams.set('view', 'watch'); if (chosen) url.searchParams.set('g', chosen); else url.searchParams.delete('g'); }
    else { url.searchParams.delete('view'); url.searchParams.delete('g'); }
    if (url.href !== location.href) history.replaceState(history.state, '', url.href);
  }
  function showSide(watch, quiet) {
    const root = app(); if (!root) return;
    remember(watch);
    root.classList.toggle('is-watch', watch);
    const seg = paint(root.querySelector('[data-wg-top]')).querySelector('.seg');
    seg.classList.toggle('w', watch); seg.querySelectorAll('button').forEach((b, n) => b.setAttribute('aria-selected', String((n === 1) === watch)));
    const host = root.querySelector('[data-wg-view]'); host.hidden = !watch;
    if (watch) {
      if (data) draw(!quiet);
      else paint(host).innerHTML = `<style>${CSS}</style><div class="card wait" aria-busy="true">${'<div class="row"><i></i><i></i><i></i></div>'.repeat(7)}</div>`;
      refresh();
    }
    else if (!quiet) [...root.children].filter(n => n.offsetHeight && n !== host && !n.matches('[data-wg-top],dialog')).forEach((n, i) => move(n, [{opacity: 0, transform: 'translateX(-22px)'}, {opacity: 1, transform: 'none'}], 280, OUT, i * 40));
  }

  function refresh() {
    load().then(d => { const same = JSON.stringify(d) === JSON.stringify(data), first = !data; data = d; follow(); if (!same) draw(first); })
      .catch(e => { if (!data) { const host = app() && app().querySelector('[data-wg-view]'); if (host) paint(host).innerHTML = `<style>${CSS}</style><div class="empty">${esc(e.message)}</div>`; } });
  }

  /* ── 自選股 ── */
  function rowsOf(group) {
    if (group) return group.rows;
    const where = {}; data.groups.forEach(g => g.rows.forEach(r => { (where[r.c] = where[r.c] || []).push(g.name); }));
    return data.all.map(c => ({c, where: (where[c] || []).join('、')}));
  }

  function rowHtml(r, group) {
    const s = data.stocks[r.c] || {n: r.c}, held = r.c in data.held;
    const sub = group && group.source ? (r.due ? '已經掉出名單' : r.place ? `第 ${r.place} 名` : '掉出名單') : r.where;
    const word = r.due ? ['due', '該賣了'] : held ? ['held', '持有中'] : ['', '我買了'];
    return `<div class="row" data-live="${esc(r.c)}" data-c="${esc(r.c)}"><button type="button" class="go"><b>${esc(s.n)}</b><small>${esc(r.c)}${sub ? '・' + esc(sub) : ''}</small></button>`
      + `<div class="px ${tone(s.t || 0)}" data-live-box data-lim="${s.lim || ''}"><data data-live-price value="${s.p || ''}">${px(s.p)}</data><small data-live-pct>${s.t == null ? '' : `<span class="${tone(s.t)}">${pct(s.t)}</span>`}</small></div>`
      + `<button type="button" class="act ${word[0]}" data-act>${word[1]}</button></div>`;
  }

  function draw(enter) {
    const root = app(), host = root && root.querySelector('[data-wg-view]'); if (!host || !data) return;
    if (chosen && !current()) chosen = '';
    const box = paint(host), group = current(), rows = rowsOf(group), old = new Map();
    const scroll = box.querySelector('.gs') ? box.querySelector('.gs').scrollLeft : 0;
    box.querySelectorAll('.row').forEach(n => old.set(n.dataset.c, n.getBoundingClientRect().top));
    const chip = (id, name, n) => `<button type="button" data-g="${esc(id)}" aria-pressed="${id === chosen}">${esc(name)} ${n}</button>`;
    let news = '';
    if (group && (group.come.length || group.leave.length)) {
      const lines = [group.come.length ? '新進：' + names(group.come) : '', group.leave.length ? '掉出：' + names(group.leave) : ''].filter(Boolean);
      news = `<div class="news"><b>名單換了</b>${lines.map(x => `<p>${esc(x)}</p>`).join('')}<button type="button" class="big" data-update>換成新名單</button></div>`;
    }
    const due = rows.filter(r => r.due).length;
    const foot = !group ? '' : !group.source ? '' : due ? `規則已經不抱這 ${due} 檔了。在庫存記下賣出後，就會從這裡消失。` : group.live ? '' : '規則現在還沒進場，這是目前的前幾名，先看就好。';
    const none = !group ? '還沒有自選股。按右邊的「編輯」加一檔，或到選股頁按「一鍵匯入自選股」。' : group.source ? '名單現在是空的。' : '這一組還沒有股票。按「編輯」放進來。';
    box.innerHTML = `<style>${CSS}</style><div class="gs" role="group" aria-label="自選股群組">${chip('', '全部', data.all.length)}${data.groups.map(g => chip(g.id, g.name, g.rows.length)).join('')}<button type="button" class="new" data-new>＋ 群組</button></div>${news}`
      + `<div class="card"><div class="cap"><span data-live-cap>${data.day ? data.day + ' 收盤' : ''}</span><button type="button" data-edit>${group && group.source ? '刪除群組' : '編輯'}</button></div>${rows.map(r => rowHtml(r, group)).join('') || `<div class="empty">${none}</div>`}</div>${foot ? `<p class="foot">${foot}</p>` : ''}<dialog></dialog>`;
    box.querySelector('.gs').scrollLeft = scroll;
    const on = box.querySelector('[data-g][aria-pressed=true]'); if (on && enter) on.scrollIntoView({block: 'nearest', inline: 'nearest'});
    box.querySelectorAll('.row').forEach((n, i) => {
      const from = old.get(n.dataset.c), top = n.getBoundingClientRect().top;
      if (!enter && from != null) { if (Math.abs(from - top) > 1) move(n, [{transform: `translateY(${from - top}px)`}, {transform: 'none'}], 280); }
      else move(n, [{opacity: 0, transform: 'translateY(12px)'}, {opacity: 1, transform: 'none'}], 280, OUT, Math.min(i, 12) * 28);
    });
    if (window.sbLive && rows.length) window.sbLive(box, link);
    if (!box.bound) { box.bound = true; box.addEventListener('click', click); }
  }

  /* 名單換了：掉出去的先滑走，再把新的補上來 */
  function swap(next) {
    const box = paint(app().querySelector('[data-wg-view]')), left = new Set((next.groups.find(g => g.id === chosen) || {rows: []}).rows.map(r => r.c));
    const out = [...box.querySelectorAll('.row')].filter(n => !left.has(n.dataset.c));
    return Promise.all(out.map((n, i) => { const done = move(n, [{transform: 'none', opacity: 1}, {transform: 'translateX(-60%)', opacity: 0}], 280, OUT, i * 28); setTimeout(() => { n.style.visibility = 'hidden'; }, calm.matches ? 0 : 270 + i * 28); return done; }))
      .then(() => { data = next; draw(false); });
  }

  function openHolding(code) {
    showSide(false); choose('*');
    const card = app().querySelector(`[data-position-code="${CSS_escape(code)}"]`), head = card && card.querySelector('summary');
    if (!head) return;
    card.scrollIntoView({block: 'center'}); setTimeout(() => head.click(), 200);
  }
  const CSS_escape = s => window.CSS && window.CSS.escape ? window.CSS.escape(s) : s;

  /* ── 記買進時選「照哪一份名單買的」：名單裡有的先幫他選好，隨時能改 ── */
  let picked = false;
  function lists() {
    if (data) return Object.fromEntries(data.groups.filter(g => g.source).map(g => [g.source, g.rows.map(r => r.c)]));
    const host = app() && app().querySelector('[data-wg-mix]');
    try { return JSON.parse(host.dataset.lists || '{}'); } catch (e) { return {}; }
  }
  /* 自己取名的組別：跟自選股的群組是同一份 */
  const COLORS = ['#B26A00', '#0B7F91', '#4A56C6', '#7A5B3A'], WEEK = '#1C6FA8', MONTH = '#8A4FA8';
  const mixHost = () => app() && app().querySelector('[data-wg-mix]');
  function own() { try { return JSON.parse(mixHost().dataset.own || '[]'); } catch (e) { return []; } }
  const label = tag => SOURCES[tag] || (own().find(x => x[0] === tag) || [])[1] || '其他';
  const short = tag => ({week: '每週', month: '每月'}[tag] || label(tag).slice(0, 4));
  const color = tag => tag === 'week' ? WEEK : tag === 'month' ? MONTH : COLORS[own().findIndex(x => x[0] === tag) % COLORS.length] || '';
  const rank = tag => { const n = ['week', 'month', ...own().map(x => x[0])].indexOf(tag); return n < 0 ? 0 : 1000 * (20 - n); };
  function setOwn(list) {
    const host = mixHost(), next = JSON.stringify(list); if (!host || host.dataset.own === next) return;
    host.dataset.own = next; ownRadios();
    app().querySelectorAll('[data-wg-tag]').forEach(h => h.redraw && h.redraw()); mix(); resort();
  }
  /* 在自選股那面新增、改名、刪除群組，庫存跟著變 */
  const follow = () => { if (data) setOwn(data.groups.filter(g => !g.source).map(g => [g.id, g.name])); };
  function newTag(name) {
    return send({action: 'newtag', name}).then(d => {
      if (!SOURCES[d.id] && !own().some(x => x[0] === d.id)) setOwn([...own(), [d.id, name.trim()]]);
      if (data) refresh();
      return d.id;
    });
  }
  function ownRadios() {
    const box = app().querySelector('[data-wg-pick]'); if (!box) return;
    const on = (box.querySelector('[name=position_tag]:checked') || {}).value;
    box.querySelectorAll('[data-own-tag]').forEach(x => x.remove());
    const last = box.querySelector('[value=none]').closest('label');
    own().forEach(([id, name]) => {
      const row = document.createElement('label'); row.dataset.ownTag = id; row.style.setProperty('--c', color(id));
      row.innerHTML = `<input type="radio" name="position_tag" value="${esc(id)}"${on === id ? ' checked' : ''}><span>${esc(name)}</span>`; last.before(row);
    });
  }
  function bindNew(box) {
    const open = box.querySelector('[data-wg-new]'), row = box.querySelector('[data-wg-name]'), input = row.querySelector('input'), go = row.querySelector('button');
    open.addEventListener('click', () => { row.hidden = !row.hidden; if (!row.hidden) { input.focus(); move(row, [{opacity: 0, transform: 'translateY(-8px)'}, {opacity: 1, transform: 'none'}], 280); } });
    const add = () => {
      if (busy || !input.value.trim()) return; busy = true;
      newTag(input.value).then(id => { picked = true; pick(id); input.value = ''; row.hidden = true; }).catch(e => { const note = box.querySelector('[data-wg-why]'); note.textContent = e.message; note.hidden = false; }).finally(() => { busy = false; });
    };
    go.addEventListener('click', add); input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); add(); } });
  }
  const listed = code => ['week', 'month'].filter(k => (lists()[k] || []).includes(code));
  function pick(tag, why) {
    const box = app() && app().querySelector('[data-wg-pick]'); if (!box) return;
    box.querySelectorAll('[name=position_tag]').forEach(x => { x.checked = x.value === tag; });
    const note = box.querySelector('[data-wg-why]'); note.textContent = why || ''; note.hidden = !why;
  }
  function suggest(code) {
    if (picked) return;
    const card = code && app().querySelector(`.position-card[data-position-code="${CSS_escape(code)}"]`), mine = listed(code);
    if (card && card.dataset.tag) pick(card.dataset.tag, `你手上這檔是「${label(card.dataset.tag)}」，先幫你選好了`);
    else if (card) pick('none');
    else if (mine.length === 1) pick(mine[0], `在你匯入的${SOURCES[mine[0]]}名單裡，先幫你選好了`);
    else if (mine.length) pick('', '兩份名單都有這檔，選你是照哪一份買的');
    else pick('none');
  }
  function buy(code) {
    const group = current(), form = app().querySelector('#p2-trade-dialog form.add'), dialog = document.getElementById('p2-trade-dialog'); if (!form) return;
    form.elements.code.value = code; form.elements.shares.value = ''; form.elements.cost.value = '';
    picked = false; if (group) pick(group.id); else suggest(code);
    try { dialog.showModal(); } catch (e) { dialog.setAttribute('open', ''); }
    form.elements.shares.focus({preventScroll: true});
  }

  function click(e) {
    const box = e.currentTarget, hit = q => e.target.closest(q); let n;
    if ((n = hit('[data-g]'))) { if (chosen !== n.dataset.g) { chosen = n.dataset.g; remember(true); draw(true); } return; }
    if (hit('[data-new]')) return edit(null, true);
    if (hit('[data-edit]')) return edit(current(), false);
    if ((n = hit('[data-update]'))) {
      const g = current(); if (busy || !g) return; busy = true; n.disabled = true;
      send({action: 'import', source: g.source, size: g.size}).then(swap).catch(err => { n.disabled = false; n.textContent = err.message; }).finally(() => { busy = false; }); return;
    }
    const row = hit('.row'); if (!row) return;
    if ((n = hit('[data-act]'))) return row.dataset.c in data.held ? openHolding(row.dataset.c) : buy(row.dataset.c);
    if (hit('.go')) visit('/web/stock-analysis?code=' + encodeURIComponent(row.dataset.c));
  }

  /* 新群組、編輯群組、編輯全部自選股、刪除匯入的群組，都是同一張面板 */
  function edit(group, fresh) {
    const box = paint(app().querySelector('[data-wg-view]')), dialog = box.querySelector('dialog'), all = !group && !fresh;
    const inside = new Set(all ? data.all : group ? group.rows.map(r => r.c) : []);
    const close = () => window.StockBotMotion ? window.StockBotMotion.close(dialog) : dialog.close();
    const list = () => data.all.map(c => `<label class="pick"><input type="checkbox" value="${esc(c)}"${inside.has(c) ? ' checked' : ''}><span>${esc((data.stocks[c] || {}).n || c)} <small>${esc(c)}</small></span></label>`).join('');
    if (group && group.source) {
      dialog.innerHTML = `<div class="grab"></div><h3>刪除「${esc(group.name)}」？</h3><p>一鍵匯入的股票會一起移出自選股。你自己加的，還有庫存，都不會動。</p><p class="err" role="alert"></p><button type="button" class="big" data-del>刪除群組</button><button type="button" class="big warn" data-close>先不要</button>`;
    } else {
      dialog.innerHTML = `<div class="grab"></div><h3 tabindex="-1" autofocus>${all ? '編輯自選股' : fresh ? '新群組' : '編輯群組'}</h3>${all ? '' : `<input type="text" data-name maxlength="10" autocomplete="off" enterkeyhint="done" placeholder="群組名字，例如：長期" aria-label="群組名字" value="${esc(group ? group.name : '')}">`}`
        + `<form class="addrow"><input type="text" data-q placeholder="加一檔：代號或名稱" aria-label="代號或名稱" autocomplete="off"><button>加入</button></form><p class="err" role="alert"></p>`
        + `<div class="picks">${list()}</div><button type="button" class="big" data-save>${all ? '沒打勾的移出自選股' : '存好'}</button>${group ? '<button type="button" class="big warn" data-del>刪除這個群組，股票留在自選股</button>' : ''}`;
    }
    const err = dialog.querySelector('.err'), fail = e => { err.textContent = e.message; }, once = work => { if (busy) return; busy = true; err.textContent = ''; work().catch(fail).finally(() => { busy = false; }); };
    const done = next => { close(); data = next; follow(); if (next.made != null && !all) chosen = next.made; remember(true); setTimeout(() => draw(true), calm.matches ? 0 : 200); };
    dialog.onclick = e => {
      if (e.target === dialog || e.target.closest('[data-close]')) return close();
      if (e.target.closest('[data-del]')) return once(() => send({action: 'delete', id: group.id}).then(done));
      if (!e.target.closest('[data-save]')) return;
      const boxes = [...dialog.querySelectorAll('.pick input')], drop = boxes.filter(x => !x.checked && inside.has(x.value)).map(x => x.value);
      if (all) return drop.length ? once(() => send({action: 'remove', drop: drop.join(',')}).then(done)) : close();
      once(() => send({action: 'save', id: group ? group.id : '', name: dialog.querySelector('[data-name]').value, drop: drop.join(','), put: boxes.filter(x => x.checked && !inside.has(x.value)).map(x => x.value).join(',')}).then(done));
    };
    const form = dialog.querySelector('form');
    if (form) form.onsubmit = e => {
      e.preventDefault(); const q = form.querySelector('[data-q]'); if (!q.value.trim()) return;
      once(() => { const before = new Set(data.all), ticked = new Set([...dialog.querySelectorAll('.pick input:checked')].map(x => x.value));
        return send({action: 'add', q: q.value}).then(next => {
          data = next; const word = q.value.trim().toUpperCase(), fresh = next.all.filter(c => !before.has(c)), added = fresh.length ? fresh : next.all.filter(c => c === word || (next.stocks[c] || {}).n === q.value.trim()); q.value = '';
          dialog.querySelector('.picks').innerHTML = list();
          dialog.querySelectorAll('.pick input').forEach(x => { x.checked = ticked.has(x.value) || added.includes(x.value); if (added.includes(x.value)) { const label = x.closest('label'); if (all) inside.add(x.value); label.parentNode.prepend(label); move(label, [{opacity: 0, transform: 'translateY(-10px)'}, {opacity: 1, transform: 'none'}], 280); } });
          if (!fresh.length && (all || !added.length)) throw new Error('這檔已經在自選股裡了');
        }); });
    };
    if (window.StockBotMotion) { delete dialog.dataset.motionReady; window.StockBotMotion.attach(dialog, dialog.querySelector('.grab')); }
    dialog.showModal();
  }

  /* ── 庫存：每一檔占幾 %，每週換／每月換／其他各占幾 % ── */
  const cards = () => { const root = app(); return root ? [...root.querySelectorAll('.p2-current-list .position-card')] : []; };
  function choose(key) { filter = key; mix(); }

  /* 換一組看：不要的往左淡掉，留下的滑到新位置，清單高度跟著收放，下面的內容不會跳 */
  let playing = [];
  function shift(change) {
    playing.forEach(stop => stop()); playing = [];
    const rows = app().querySelector('.p2-current-list .rows');
    if (!rows || calm.matches || !rows.animate) return change();
    const top = () => rows.getBoundingClientRect().top, seen = new Map(), start = top(), tall = rows.offsetHeight;
    cards().forEach(c => { if (!c.hidden) seen.set(c, c.getBoundingClientRect().top - start); });
    change();
    const base = top(), next = rows.offsetHeight, run = (node, frames, ms, delay = 0) => { const a = node.animate(frames, {duration: ms, delay, easing: OUT, fill: 'backwards'}); playing.push(() => a.cancel()); return a; };
    let fresh = 0, gone = 0;
    if (getComputedStyle(rows).position === 'static') rows.style.position = 'relative';
    cards().forEach(c => {
      const was = seen.get(c);
      if (c.hidden) {
        if (was == null) return;
        const ghost = c.cloneNode(true); ghost.hidden = false; ghost.removeAttribute('data-position-code'); ghost.setAttribute('aria-hidden', 'true');
        ghost.style.cssText = `position:absolute!important;left:0!important;right:0!important;top:${was}px!important;margin:0!important;pointer-events:none`;
        rows.appendChild(ghost); playing.push(() => ghost.remove());
        const wait = Math.min(gone++, 8) * 20;
        run(ghost, [{opacity: 1, transform: 'none'}, {opacity: 0, transform: 'translateX(-46px)'}], 200, wait).finished.catch(() => 0).then(() => ghost.remove());
        setTimeout(() => { ghost.style.visibility = 'hidden'; }, wait + 190);
      } else if (was == null) run(c, [{opacity: 0, transform: 'translateX(-46px)'}, {opacity: 1, transform: 'none'}], 280, 60 + Math.min(fresh++, 8) * 28);
      else { const from = was - (c.getBoundingClientRect().top - base); if (Math.abs(from) > 1) run(c, [{transform: `translateY(${from}px)`}, {transform: 'none'}], 420); }
    });
    run(rows, [{height: tall + 'px', overflow: 'clip'}, {height: next + 'px', overflow: 'clip'}], 420);
  }
  /* 名單裡有、庫存也有，卻沒標買法的：問一次，按了才標，不自己猜 */
  const SKIP = 'sb-wg-skip';
  const skipped = () => { try { return JSON.parse(localStorage.getItem(SKIP) || '[]'); } catch (e) { return []; } };
  function missing(list) {
    const no = skipped(), found = list.filter(x => !x.tag).map(x => ({code: x.card.dataset.positionCode, name: x.card.dataset.sortName, from: listed(x.card.dataset.positionCode)}))
      .filter(x => x.from.length && !no.includes(x.code + x.from.join('')));
    return found.length ? {from: found[0].from, rows: found.filter(x => x.from.join() === found[0].from.join())} : null;
  }
  function ask(box, q) {
    const key = q ? q.from.join() + q.rows.map(x => x.code).join() : ''; if (box.dataset.key === key) return;
    const was = box.offsetHeight; box.dataset.key = key; box.hidden = !q; if (!q) return;
    box.innerHTML = `<b>${q.from.length > 1 ? '這幾檔是照哪一份名單買的？' : `這幾檔是照「${SOURCES[q.from[0]]}」買的嗎？`}</b><div class="who">${q.rows.map(x => `<button type="button" data-who="${esc(x.code)}" data-sig="${esc(x.code + x.from.join(''))}" aria-pressed="true">${esc(x.name)}</button>`).join('')}</div>${q.rows.length > 1 ? '<p>不是的，點一下名字拿掉。</p>' : ''}`
      + `<div class="yes">${q.from.map(k => `<button type="button" class="big" data-yes="${k}">${q.from.length > 1 ? SOURCES[k] : `標成${SOURCES[k]}`}</button>`).join('')}<button type="button" class="big warn" data-no>都不是</button></div>`;
    if (!was) move(box, [{height: 0, opacity: 0}, {height: box.offsetHeight + 'px', opacity: 1}], 280);
  }
  function answer(e) {
    const box = e.currentTarget, who = e.target.closest('[data-who]'), yes = e.target.closest('[data-yes]'), all = [...box.querySelectorAll('[data-who]')];
    if (who) { who.setAttribute('aria-pressed', String(who.getAttribute('aria-pressed') !== 'true')); box.querySelectorAll('[data-yes]').forEach(b => { b.disabled = !all.some(x => x.getAttribute('aria-pressed') === 'true'); }); return; }
    if (busy || (!yes && !e.target.closest('[data-no]'))) return;
    const mine = yes ? all.filter(x => x.getAttribute('aria-pressed') === 'true') : [], codes = mine.map(x => x.dataset.who);
    const finish = () => {
      try { localStorage.setItem(SKIP, JSON.stringify([...new Set([...skipped(), ...all.filter(x => !mine.includes(x)).map(x => x.dataset.sig)])].slice(-200))); } catch (err) { /* 記不住就下次再問 */ }
      const tall = box.offsetHeight + 'px';
      move(box, [{height: tall, opacity: 1}, {height: 0, opacity: 0}], 200).then(() => {
        cards().forEach(c => { if (codes.includes(c.dataset.positionCode)) { c.dataset.tag = yes.dataset.yes; if (data && c.dataset.positionCode in data.held) data.held[c.dataset.positionCode] = yes.dataset.yes; const h = c.querySelector('[data-wg-tag]'); if (h && h.redraw) h.redraw(); } });
        mix(); resort();
        cards().filter(c => codes.includes(c.dataset.positionCode)).forEach((c, i) => move(c.querySelector('.wg-tag'), [{transform: 'none'}, {transform: 'scale(1.3)', offset: .4}, {transform: 'none'}], 420, POP, i * 60));
      });
    };
    if (!codes.length) return finish();
    busy = true; yes.disabled = true;
    send({action: 'tag', code: codes.join(','), tag: yes.dataset.yes}).then(finish).catch(() => { yes.disabled = false; yes.textContent = '沒存到，再按一次'; }).finally(() => { busy = false; });
  }
  function mix() {
    const root = app(), host = root && root.querySelector('[data-wg-mix]'); if (!host) return;
    const list = cards().map(card => ({card, tag: rank(card.dataset.tag) ? card.dataset.tag : '', value: Number(card.dataset.sortValue) || 0, gain: Number(card.dataset.sortPl) || 0, rate: Number(card.dataset.sortPct) || 0}))
      .map(x => ({...x, cost: x.gain && x.rate ? x.gain / x.rate * 100 : x.value - x.gain}));
    const total = list.reduce((a, x) => a + x.value, 0), tagged = list.some(x => x.tag), asking = missing(list), grouped = tagged || !!asking;
    if (!tagged) filter = '*';
    if (filter !== '*' && !list.some(x => x.tag === filter)) filter = '*';
    // 股名旁的占比和上面資產配置長條同一個分母（含現金），兩邊才對得起來。
    const cash = Number(root.querySelector('.position-allocation')?.dataset.allocationCash || 0);
    list.forEach(x => {
      const name = x.card.querySelector('.p4-name'), word = total && x.value ? (x.value / (total + cash) * 100).toFixed(1) + '%' : '', sort = grouped ? short(x.tag) : '';
      if (name && name.dataset.share !== word) name.dataset.share = word;
      let chip = x.card.querySelector('.wg-tag');
      if (sort && !chip) { chip = document.createElement('span'); chip.className = 'wg-tag'; chip.setAttribute('role', 'button'); name.before(chip); }
      if (chip && !sort) chip.remove();
      else if (chip) { if (chip.textContent !== sort) chip.textContent = sort; if (chip.dataset.wgChip !== x.tag || !chip.dataset.len) chip.dataset.wgChip = x.tag; chip.dataset.len = /^[\x20-\x7e]+$/.test(sort) ? 'abc' : sort.length; chip.style.setProperty('--c', color(x.tag)); const say = filter === x.tag ? '看全部持股' : `只看${label(x.tag)}`; if (chip.getAttribute('aria-label') !== say) chip.setAttribute('aria-label', say); }
      x.card.dataset.sortGroup = rank(x.tag) + (total ? x.value / total * 100 : 0);
      x.card.hidden = filter !== '*' && x.tag !== filter;
    });
    root.classList.toggle('wg-on', grouped); const head = root.querySelector('[data-p3-sort=group]'); if (head) head.hidden = !grouped;
    host.hidden = !grouped; if (!grouped) return;
    const sum = key => { const mine = key === '*' ? list : list.filter(x => x.tag === key), value = mine.reduce((a, x) => a + x.value, 0), gain = mine.reduce((a, x) => a + x.gain, 0), cost = mine.reduce((a, x) => a + x.cost, 0); return {key, n: mine.length, value, gain, share: total ? value / total * 100 : 0, rate: cost > 0 ? gain / cost * 100 : 0}; };
    const parts = ['*', 'week', 'month'].map(sum), hide = masked();
    const word = x => SOURCES[x.key] || '全部', money = v => hide ? '••••' : Math.round(v).toLocaleString('en-US');
    const on = filter !== '*' && (parts.find(x => x.key === filter) || sum(filter)), box = paint(host);
    if (!box.bound) {
      box.bound = true;
      box.innerHTML = `<style>${CSS}</style><div class="mix"><div class="ms"><i></i>${parts.map(x => `<button type="button" class="m" data-m="${x.key}"><small>${word(x)}</small><b></b><em></em></button>`).join('')}</div><div class="more" hidden><p></p></div></div><div class="ask" hidden></div>`;
      box.querySelector('.ask').addEventListener('click', answer);
      box.addEventListener('click', e => {
        const b = e.target.closest('[data-m]'); if (!b || b.dataset.m === filter) return;
        shift(() => choose(b.dataset.m));
        move(b.querySelector('b'), [{transform: 'none'}, {transform: 'scale(1.13)', offset: .4}, {transform: 'none'}], 420, POP);
      });
    }
    box.querySelector('.mix').hidden = !tagged; ask(box.querySelector('.ask'), asking);
    /* 只換字，不重畫：藍底才滑得過去 */
    const put = (node, text) => { if (node.textContent !== text) node.textContent = text; };
    parts.forEach((x, n) => {
      const b = box.querySelector(`[data-m="${x.key}"]`), em = b.querySelector('em');
      put(b.querySelector('b'), x.share.toFixed(1) + '%'); put(em, (!hide && x.gain > 0 ? '+' : '') + money(x.gain)); em.className = hide ? '' : tone(x.gain);
      b.setAttribute('aria-pressed', String(x.key === filter)); if (x.key === filter) box.querySelector('.ms').style.setProperty('--at', n);
    });
    box.querySelector('.ms>i').style.opacity = filter ? 1 : 0;
    const more = box.querySelector('.more'), line = more.firstChild, open = !more.hidden, changed = more.dataset.key !== filter;
    if (on) { put(line, `${SOURCES[on.key] ? '' : `${label(on.key)} `}${on.n} 檔，${SOURCES[on.key] ? '' : `占 ${on.share.toFixed(1)}%，`}市值 ${money(on.value)}，${on.gain < 0 ? '賠' : '賺'} ${hide ? '••••' : Math.abs(on.rate).toFixed(1) + '%'}`); more.hidden = false; }
    if (changed) {
      const full = line.offsetHeight + 'px';
      if (on && !open) move(more, [{height: 0, opacity: 0}, {height: full, opacity: 1}], 280);
      else if (on) move(line, [{opacity: 0, transform: 'translateY(8px)'}, {opacity: 1, transform: 'none'}], 280);
      else if (open) move(more, [{height: full, opacity: 1}, {height: 0, opacity: 0}], 200).then(() => { if (filter === '*') more.hidden = true; });
      more.dataset.key = filter;
    }
  }

  function tagPicker(host) {
    const box = paint(host), code = host.dataset.wgTag, card = host.closest('.position-card'); let naming = false;
    const show = note => {
      const now = rank(card.dataset.tag) ? card.dataset.tag : '', all = [['week', '每週換'], ['month', '每月換'], ...own(), ['', '其他']];
      box.innerHTML = `<style>${CSS}</style><div class="tag"><span>${esc(note || '組別')}</span>${all.map(([k, w]) => `<button type="button" data-k="${esc(k)}" aria-pressed="${now === k}">${esc(w)}</button>`).join('')}<button type="button" data-add aria-expanded="${naming}">＋</button></div>`
        + (naming ? '<form class="addrow"><input type="text" maxlength="4" placeholder="自己取名，最多 4 個字" aria-label="組別名字" autocomplete="off" enterkeyhint="done"><button>新增</button></form>' : '');
      const form = box.querySelector('form'); if (!form) return;
      form.onsubmit = e => {
        e.preventDefault(); const name = form.querySelector('input').value; if (busy || !name.trim()) return; busy = true;
        newTag(name).then(id => { naming = false; busy = false; put(id); }).catch(err => { busy = false; show(err.message); });
      };
    };
    function put(tag) {
      const before = card.dataset.tag || ''; if (busy) return; if (before === tag) return show();
      busy = true; card.dataset.tag = tag; show(); mix(); resort();
      send({action: 'tag', code, tag}).then(() => { if (data && code in data.held) data.held[code] = tag; }).catch(() => { card.dataset.tag = before; show('沒存到，再按一次'); mix(); resort(); }).finally(() => { busy = false; });
    }
    show(); host.redraw = () => { if (!naming) show(); };
    box.addEventListener('click', e => {
      if (e.target.closest('[data-add]')) { naming = !naming; show(); const form = box.querySelector('form'); if (form) { form.querySelector('input').focus(); move(form, [{opacity: 0, transform: 'translateY(-8px)'}, {opacity: 1, transform: 'none'}], 280); } return; }
      const b = e.target.closest('[data-k]'); if (b) put(b.dataset.k);
    });
  }

  /* 點每檔最左邊的組別：只看那一組，再點一次看全部；不打開那一檔 */
  let sorting = false;
  function tapTag(e) {
    const root = app(); if (!root || !root.contains(e.target)) return;
    /* 點標題排序：每一列滑到新位置 */
    const head = e.target.closest && e.target.closest('[data-p3-sort]');
    if (head && !sorting) { e.preventDefault(); e.stopImmediatePropagation(); sorting = true; try { shift(() => head.click()); } finally { sorting = false; } return; }
    const chip = e.target.closest && e.target.closest('.wg-tag'); if (!chip) return;
    e.preventDefault(); e.stopImmediatePropagation();
    shift(() => choose(filter === chip.dataset.wgChip ? '*' : chip.dataset.wgChip));
  }
  /* 改了組別，正照組別排的話就重新排 */
  function resort() { const pick = app().querySelector('[data-p2-sort]'); if (pick && pick.value === 'group') pick.dispatchEvent(new Event('change', {bubbles: true})); }

  function bind() {
    const root = app(), top = root && root.querySelector('[data-wg-top]'); if (!top || root.dataset.wgBound) return;
    root.dataset.wgBound = '1'; filter = '*';
    const box = paint(top);
    box.innerHTML = `<style>${CSS}</style><div class="seg" role="tablist" aria-label="庫存或自選股"><i></i><button type="button" role="tab" aria-selected="true">庫存</button><button type="button" role="tab" aria-selected="false">自選股</button></div>`;
    box.querySelectorAll('button').forEach((b, n) => b.addEventListener('click', () => { if (root.classList.contains('is-watch') !== (n === 1)) showSide(n === 1); }));
    root.querySelectorAll('[data-wg-tag]').forEach(tagPicker); ownRadios(); bindNew(root.querySelector('[data-wg-pick]'));
    root.addEventListener('click', e => { const open = e.target.closest('[data-p2-add],[data-p2-buy]'); if (open) { picked = false; suggest(open.dataset.p2Buy || (root.querySelector('#p2-trade-code') || {}).value || ''); } if (e.target.closest('[data-home-privacy-toggle]')) setTimeout(mix, 30); }, true);
    root.addEventListener('input', e => { if (e.target.id === 'p2-trade-code') suggest(e.target.value.trim().toUpperCase()); });
    root.addEventListener('change', e => { if (e.target.name === 'position_tag') { picked = true; const note = root.querySelector('[data-wg-why]'); if (note) note.hidden = true; } });
    const rows = root.querySelector('.p2-current-list .rows');
    if (rows) new MutationObserver(() => mix()).observe(rows, {subtree: true, attributes: true, attributeFilter: ['data-sort-value', 'data-sort-pl']});
    mix();
    const ask = new URLSearchParams(location.search);
    if (ask.get('view') === 'watch') { chosen = ask.get('g') || ''; showSide(true, true); }
  }

  /* ── 選股頁：一鍵匯入自選股 ── */
  function fly(button) {
    const goal = document.querySelector('.app-bottom-nav a[href*="/web/positions"]'); if (!goal || calm.matches) return;
    const a = button.getBoundingClientRect(), b = goal.getBoundingClientRect(), box = button.closest('.sw-card');
    const list = [...(box ? box.querySelectorAll('.sw-row') : [])].map(r => (r.querySelector('b') || {}).textContent).filter(Boolean).slice(0, 6);
    (list.length ? list : ['名單']).forEach((name, i) => {
      const pill = document.createElement('span'); pill.textContent = name.slice(0, 6);
      pill.style.cssText = `position:fixed;z-index:9999;left:${a.left + 16 + (i % 3) * (a.width / 3.2)}px;top:${a.top - (i > 2 ? 40 : 4)}px;padding:7px 13px;border-radius:17px;background:#1C5A86;color:#fff;font:700 14px/1.3 system-ui;pointer-events:none;opacity:0`;
      document.body.appendChild(pill);
      const p = pill.getBoundingClientRect(), dx = b.left + b.width / 2 - p.left - p.width / 2, dy = b.top + 14 - p.top - p.height / 2;
      pill.animate([{transform: 'scale(.7)', opacity: 0}, {transform: 'translateY(-26px) scale(1.04)', opacity: 1, offset: .3, easing: 'cubic-bezier(.45,.05,.3,1)'}, {transform: `translate(${dx}px,${dy}px) scale(.3)`, opacity: .2}], {duration: 760, delay: i * 60, easing: OUT}).finished.catch(() => 0).then(() => pill.remove());
    });
    move(goal, [{transform: 'none'}, {transform: 'scale(1.16)'}, {transform: 'none'}], 420, POP, 720);
  }
  /* 要比「點一列打開那一檔」更早收到，所以掛在 window */
  window.addEventListener('click', tapTag, true);
  document.addEventListener('click', e => {
    const button = e.target.closest && e.target.closest('[data-watch-import]'); if (!button || busy) return;
    const source = button.dataset.watchImport, size = button.dataset.size; busy = true; button.disabled = true; const word = button.textContent; button.textContent = '匯入中…';
    send({action: 'import', source, size, brief: '1'}).then(() => {
      fly(button); data = null;
      document.querySelectorAll('#swing-list a.wg-go').forEach(a => { if (!a.href.includes('g=' + source)) return; const other = document.createElement('button'); other.type = 'button'; other.className = 'wg-go'; other.dataset.watchImport = source; other.dataset.size = a.dataset.size; other.textContent = '一鍵匯入自選股'; a.replaceWith(other); });
      const a = document.createElement('a'); a.className = 'wg-go'; a.dataset.appNav = '1'; a.dataset.size = size; a.href = link(`/web/positions?view=watch&g=${source}`); a.textContent = `已在自選股「${SOURCES[source]}」，去看`;
      button.replaceWith(a); move(a, [{transform: 'scale(.96)', opacity: .4}, {transform: 'none', opacity: 1}], 280, POP);
      document.dispatchEvent(new CustomEvent('stockbot:watch-imported'));
    }).catch(err => { button.disabled = false; button.textContent = err.message; setTimeout(() => { if (button.isConnected) button.textContent = word; }, 2600); }).finally(() => { busy = false; });
  });

  document.addEventListener('stockbot:watchchanged', () => { if (data) refresh(); });

  window.StockBotWatch = {bind};
  bind();
  ['DOMContentLoaded', 'stockbot:page-ready', 'stockbot:page-enter'].forEach(name => document.addEventListener(name, bind));
})();
