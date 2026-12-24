/* 回顧畫面的共用工具：把資料整理成好畫的樣子、畫 SVG 的小函式、照時間播放動畫。
   每一款風格是 styles/NN.js，只有抽到那一款才會下載。 */
export const UP = '#e5383b', DOWN = '#0f7a4d';
const HIDDEN = '＊＊＊＊';
let hidden = false;
export const hide = on => { hidden = on; };

/* ── 文字 ── */
const wide = ch => ch.charCodeAt(0) > 0x2e7f ? 1 : /[,.·:'|\s]/.test(ch) ? .32 : ch === '%' ? .92 : /[A-Z]/.test(ch) ? .76 : .69;
export const width = (text, size, ls = 0) => [...String(text)].reduce((sum, ch) => sum + wide(ch) * size + ls, 0);
const safe = text => String(text).replace(/[&<>"]/g, ch => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[ch]));
export const cut = (text, n) => [...String(text)].length > n ? [...String(text)].slice(0, n - 1).join('') + '…' : String(text);

/* 一行字；mw 是最多能用的寬度，放不下就縮小。f 換字體：serif 或 pixel。 */
export function T(x, y, text, size, fill, o = {}) {
  let ls = o.ls || 0;
  const need = width(text, size, ls);
  if (o.mw && need > o.mw) { const k = o.mw / need; size *= k; ls *= k; }
  return `<text x="${x}" y="${y}" font-size="${+size.toFixed(1)}" font-weight="${o.w || 900}" fill="${fill}"${o.a ? ` text-anchor="${o.a}"` : ''}${ls ? ` letter-spacing="${ls.toFixed(2)}"` : ''}${o.op ? ` opacity="${o.op}"` : ''}${o.f ? ` class="${o.f}"` : ''}${o.data || ''}>${safe(text)}</text>`;
}
/* 會從 0 跳到定位的金額。 */
export const N = (x, y, v, size, fill, o = {}) => {
  const text = (o.pre || '') + (o.abs ? abs(v) : money(v));
  return T(x, y, text, size, fill, {...o, data: hidden ? '' : ` data-count="${v}" data-abs="${o.abs ? 1 : ''}" data-pre="${o.pre || ''}"`});
};
export const R = (x, y, w, h, fill, rx = 0, more = '') => `<rect x="${x}" y="${y}" width="${Math.max(0, w)}" height="${Math.max(0, h)}" rx="${rx}" fill="${fill}" ${more}/>`;
export const C = (x, y, r, fill, more = '') => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" ${more}/>`;
export const L = (x1, y1, x2, y2, c, w = 2, more = '') => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${c}" stroke-width="${w}" ${more}/>`;
export const P = (d, fill, more = '') => `<path d="${d}" fill="${fill}" ${more}/>`;
export const BG = fill => R(0, 0, 390, 844, fill, 0, 'data-still');
export const grad = (id, ...stops) => `<defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">${stops.map((c, i) => `<stop offset="${i / (stops.length - 1)}" stop-color="${c}"/>`).join('')}</linearGradient></defs>`;
/* 會動的一組：fx 是動作，at 幾秒開始，dur 多久，o 是中心點 "x,y"，n 是動作自己的數字。 */
export const G = (fx, body, o = {}) => `<g data-fx="${fx}" data-at="${o.at ?? 0}" data-dur="${o.dur ?? .5}"${o.o ? ` data-o="${o.o}"` : ''}${o.n != null ? ` data-n="${o.n}"` : ''}${o.path ? ` data-path="${o.path}"` : ''}>${body}</g>`;
export const STILL = body => `<g data-still>${body}</g>`;

/* ── 數字 ── */
const comma = v => Math.round(Math.abs(v)).toLocaleString('en-US');
export const money = v => hidden ? HIDDEN : v == null ? '—' : (v > 0 ? '+' : v < 0 ? '−' : '') + comma(v);
export const abs = v => hidden ? HIDDEN : v == null ? '—' : comma(v);
export const short = v => hidden ? '＊＊' : v == null ? '—' : Math.abs(v) >= 9999.5 ? (v > 0 ? '+' : '−') + (Math.abs(v) / 1e4).toFixed(Math.abs(v) >= 1e6 ? 0 : 1) + '萬' : money(v);
export const pct = v => v == null ? '—' : (v > .049 ? '+' : v < -.049 ? '−' : '') + Math.abs(v).toFixed(1) + '%';
export const pabs = v => v == null ? '—' : Math.abs(v).toFixed(1) + '%';
export const tone = v => v > 0 ? UP : v < 0 ? DOWN : '#6b7784';
export const glow = v => v > 0 ? '#ff9d8f' : v < 0 ? '#7ee0a6' : '#cfd8e0';

/* ── 資料 ── */
const WEEK = '日一二三四五六';
const day = text => { const [y, m, d] = text.split('-').map(Number); return {y, m, d, w: new Date(Date.UTC(y, m - 1, d)).getUTCDay(), t: Date.UTC(y, m - 1, d) / 864e5}; };
const back = (a, b) => ((1 + b / 100) / (1 + a / 100) - 1) * 100;

export function view(raw) {
  const week = raw.kind === 'week', days = raw.days.map(([date, v, you, mkt]) => ({date, on: day(date), v, you, mkt}));
  const groups = [];
  days.forEach(row => {
    const key = week ? row.date : Math.floor((row.on.t + 3) / 7), last = groups[groups.length - 1];
    if (last && last.key === key) last.rows.push(row); else groups.push({key, rows: [row]});
  });
  let you = 0, mkt = 0;
  const steps = groups.map((g, i) => {
    const a = g.rows[0], b = g.rows[g.rows.length - 1], step = {
      l: week ? '週' + WEEK[a.on.w] : `第 ${i + 1} 週`, s: week ? '週' + WEEK[a.on.w] : `${a.on.m}/${a.on.d}`,
      dt: a === b ? `${a.on.m}/${a.on.d}` : `${a.on.m}/${a.on.d}–${b.on.d}`,
      v: g.rows.reduce((sum, r) => sum + (r.v || 0), 0), you: back(you, b.you), mkt: back(mkt, b.mkt), cy: b.you, cm: b.mkt};
    you = b.you; mkt = b.mkt;
    return step;
  });
  const first = days[0].on, last = days[days.length - 1].on, up = raw.total >= 0;
  const stocks = raw.stocks.filter(s => s[2]).map(([code, n, v, p]) => ({code, n: cut(n, 6), full: n, v, p}));
  const side = stocks.filter(s => s.v > 0 === up), value = [raw.from];
  steps.forEach(s => value.push(value[value.length - 1] + s.v));
  const by = [...steps].sort((a, b) => a.v - b.v);
  return {
    raw, week, up, steps, stocks, side, total: raw.total, you: raw.you, mkt: raw.market,
    lead: raw.you == null || raw.market == null ? null : raw.you - raw.market,
    from: raw.from, to: raw.to, path: value, sideTotal: side.reduce((sum, s) => sum + Math.abs(s.v), 0) || 1,
    W: week ? '這週' : '這個月', B: week ? '本週' : '本月', NX: week ? '下週' : '下個月', U: week ? '週' : '月', D: week ? '一天' : '一週',
    range: `${first.m}/${first.d}–${last.m}/${last.d}`, year: last.y, month: last.m, no: `${last.m}${String(last.d).padStart(2, '0')}`,
    long: `${last.y} 年 ${last.m} 月 ${last.d} 日　星期${WEEK[last.w]}`, start: week ? '週初' : '月初',
    ups: stocks.filter(s => s.v > 0).length, downs: stocks.filter(s => s.v < 0).length,
    best: by[by.length - 1], worst: by[0], top: side[0] || {n: '—', v: 0, p: null},
    big: Math.abs(raw.you || 0) >= 5, last: steps[steps.length - 1],
  };
}
/* 一句話說和大盤比的結果。 */
export const versus = d => d.lead == null ? `${d.W}還沒有大盤可以比` : Math.abs(d.lead) < .05 ? '和大盤一樣' : d.lead > 0 ? `贏大盤 ${pabs(d.lead)}` : `輸大盤 ${pabs(d.lead)}`;
export const both = d => `大盤 ${pct(d.mkt)}　你 ${pct(d.you)}`;
export const pick = (d, win, lose) => d.up ? win : lose;

/* ── 動畫：每一格都由時間 t 算出來，所以能暫停、能重播 ── */
const c1 = x => Math.max(0, Math.min(1, x));
export const ease = x => 1 - Math.pow(1 - c1(x), 3);
const spring = x => { x = c1(x); return x === 1 ? 1 : 1 - Math.pow(2, -9 * x) * Math.cos(x * 9); };

export function stage(svg) {
  const jobs = [];
  for (const el of svg.children) {
    if (el.tagName === 'defs' || el.hasAttribute('data-still') || el.dataset.fx) continue;
    const box = el.getBBox();
    jobs.push(rise(el, .04 + Math.max(0, box.y - 60) / 844 * .75));
  }
  svg.querySelectorAll('[data-fx]').forEach(el => jobs.push(play(el, svg)));
  svg.querySelectorAll('[data-count]').forEach(el => {
    const v = +el.dataset.count, end = el.textContent, pre = el.dataset.pre, show = el.dataset.abs ? abs : money;
    jobs.push(t => { const k = ease((t - .25) / 1.1); el.textContent = k >= 1 ? end : pre + show(v * k || Math.sign(v)); });
  });
  return (t, still) => jobs.forEach(job => job(t, still));
}
function rise(el, at) {
  const own = el.getAttribute('transform') || '', op = el.getAttribute('opacity');
  let done = false;
  return t => {
    const k = ease((t - at) / .42);
    if (done && k >= 1) return;
    done = k >= 1;
    el.style.opacity = k >= 1 ? '' : k * (op || 1);
    k >= 1 && !own ? el.removeAttribute('transform') : el.setAttribute('transform', `translate(0 ${((1 - k) * 22).toFixed(1)}) ${own}`);
  };
}
const FX = {
  /* 一次就停的 */
  pop: k => ({s: spring(k), op: k * 6}),
  up: (k, n) => ({y: (1 - ease(k)) * (n || 60), op: k * 4}),
  left: (k, n) => ({x: -(1 - ease(k)) * (n || 80), op: k * 3}),
  right: (k, n) => ({x: (1 - ease(k)) * (n || 80), op: k * 3}),
  drop: (k, n) => ({y: -(1 - ease(k)) * (n || 120), op: k * 5}),
  fall: (k, n) => ({y: -(1 - k * k) * (n || 330), op: k > 0 ? 1 : 0}),
  growY: k => ({sy: ease(k), op: k > 0 ? 1 : 0}),
  growX: k => ({sx: ease(k), op: k > 0 ? 1 : 0}),
  fade: k => ({op: ease(k)}),
  stamp: k => ({s: 1 + (1 - ease(k)) * 1.3, op: k * 3}),
  turn: (k, n) => ({r: (1 - ease(k)) * (n || 90), op: k * 4}),
  /* 一直動的：t 是秒 */
  spin: (_k, n, t) => ({r: t * (n || 40)}),
  bob: (_k, n, t) => ({y: Math.sin(t * 2.2) * (n || 6)}),
  sway: (_k, n, t) => ({r: Math.sin(t * 1.7) * (n || 4)}),
  rain: (_k, n, t) => { const y = (t * 34 + n * 7) % 16; return {x: -y * .4, y}; },
  snow: (_k, n, t) => ({x: Math.sin(t + n) * 8, y: (t * 26 + n * 53) % 420, r: t * 30}),
  swim: (_k, n, t) => ({x: Math.sin(t * .8 + n) * 10, y: Math.sin(t * 1.3 + n * 2) * 5}),
  bubble: (_k, n, t) => { const y = (t * 30 + n * 23) % 90; return {y: -y, op: 1 - y / 90}; },
  blink: (_k, n, t) => ({op: Math.sin(t * 3 + n) > -.4 ? 1 : .25}),
  wave: (_k, n, t) => ({x: -((t * (n || 24)) % 80)}),
  shake: (_k, n, t) => ({x: t % 2.4 < .35 ? Math.sin(t * 60) * (n || 3) : 0}),
};
const LOOP = new Set(['spin', 'bob', 'sway', 'rain', 'snow', 'swim', 'bubble', 'blink', 'wave', 'shake']);
function play(el, svg) {
  const {fx} = el.dataset, at = +el.dataset.at, dur = +el.dataset.dur, n = +el.dataset.n || 0;
  if (fx === 'draw') {
    const line = el.querySelector('path'), len = line.getTotalLength(), dash = line.getAttribute('stroke-dasharray');
    return t => {
      const k = ease((t - at) / dur);
      if (dash) { el.style.opacity = k; return; }
      line.setAttribute('stroke-dasharray', len); line.setAttribute('stroke-dashoffset', len * (1 - k));
    };
  }
  if (fx === 'along') {              // 沿著一條路走到 n（0 到 1）
    const road = svg.querySelector('#' + el.dataset.path), len = road.getTotalLength(), turn = el.dataset.o === 'turn';
    return t => {
      const k = ease((t - at) / dur) * n * len, p = road.getPointAtLength(k), q = road.getPointAtLength(Math.min(len, k + 2));
      const angle = turn ? Math.atan2(q.y - p.y, q.x - p.x) * 180 / Math.PI : 0;
      el.setAttribute('transform', `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)}) rotate(${angle.toFixed(1)})`);
    };
  }
  let [ox, oy] = (el.dataset.o || '').split(',').map(Number);
  if (!el.dataset.o) { const b = el.getBBox(); ox = b.x + b.width / 2; oy = b.y + b.height / 2; }
  const loop = LOOP.has(fx);
  let done = false;
  return (t, still) => {
    const k = c1((t - at) / dur);
    if (!loop && done && k >= 1) return;
    done = k >= 1;
    const m = FX[fx](k, n, still ? n * .4 : t), {x = 0, y = 0, r = 0} = m, sx = m.sx ?? m.s ?? 1, sy = m.sy ?? m.s ?? 1;
    el.setAttribute('transform', `translate(${x.toFixed(2)} ${y.toFixed(2)})` + (r ? ` rotate(${r.toFixed(2)} ${ox} ${oy})` : '')
      + (sx !== 1 || sy !== 1 ? ` translate(${(ox * (1 - sx)).toFixed(2)} ${(oy * (1 - sy)).toFixed(2)}) scale(${Math.max(.001, sx).toFixed(4)} ${Math.max(.001, sy).toFixed(4)})` : ''));
    if (m.op != null) el.style.opacity = c1(m.op);
  };
}

/* ── 共用的圖 ── */
/* 方塊圖：面積就是金額。 */
export function squares(items, x, y, w, h) {
  const out = [], total = items.reduce((sum, i) => sum + Math.abs(i.v), 0) || 1, list = items.map(i => [i, Math.abs(i.v) * w * h / total]);
  const worst = (row, side) => { const s = row.reduce((a, b) => a + b[1], 0); return Math.max(...row.map(r => Math.max(side * side * r[1] / (s * s), s * s / (side * side * r[1])))); };
  while (list.length) {
    const side = Math.min(w, h), row = [list.shift()];
    while (list.length && worst([...row, list[0]], side) <= worst(row, side)) row.push(list.shift());
    const sum = row.reduce((a, b) => a + b[1], 0), thick = sum / side;
    let off = 0;
    row.forEach(([item, area]) => { const len = area / thick; out.push(w >= h ? [item, x, y + off, thick, len] : [item, x + off, y, len, thick]); off += len; });
    if (w >= h) { x += thick; w -= thick; } else { y += thick; h -= thick; }
  }
  return out;
}
/* 前幾名加一格「其他」。 */
export function top(items, n) {
  if (items.length <= n) return items;
  const rest = items.slice(n - 1);
  return [...items.slice(0, n - 1), {n: `其他 ${rest.length} 檔`, v: rest.reduce((sum, i) => sum + i.v, 0), p: null, rest: true}];
}
export const cloud = (x, y, s, c) => `<g transform="translate(${x} ${y}) scale(${s})" fill="${c}"><circle cx="-34" cy="6" r="24"/><circle cy="-10" r="36"/><circle cx="36" cy="4" r="27"/><rect x="-56" y="4" width="118" height="28" rx="14"/></g>`;
export const drops = (x, y, n, s = 1, c = '#7cc4ff') => Array.from({length: n}, (_, i) => { const dx = x + i % 5 * 22 * s - 44 * s + Math.floor(i / 5) % 2 * 10, dy = y + Math.floor(i / 5) * 24 * s; return G('rain', `<path d="M${dx} ${dy}l${-6 * s} ${14 * s}" stroke="${c}" stroke-width="${4 * s}" stroke-linecap="round"/>`, {n: i, o: '0,0'}); }).join('');
export const sun = (x, y, r, c = '#ffc93c', ray = '#ffb02e') => G('spin', Array.from({length: 10}, (_, i) => { const a = i * Math.PI / 5; return L(x + Math.cos(a) * (r + 8), y + Math.sin(a) * (r + 8), x + Math.cos(a) * (r + 18), y + Math.sin(a) * (r + 18), ray, 5, 'stroke-linecap="round"'); }).join(''), {o: `${x},${y}`, n: 14}) + C(x, y, r, c);
export const bolt = (x, y, s) => G('blink', `<path transform="translate(${x} ${y}) scale(${s})" d="M4 0L-14 30H-2L-10 56L18 18H4L14 0Z" fill="#ffd43b"/>`, {o: '0,0'});
/* 走勢：你和大盤兩條線，回傳 [你的路徑, 大盤的路徑, 你的點, 大盤的點, y 函式]。 */
export function lines(d, x, y, w, h) {
  const you = [0, ...d.steps.map(s => s.cy)], mkt = [0, ...d.steps.map(s => s.cm)], all = [...you, ...mkt];
  const hi = Math.max(...all), lo = Math.min(...all), span = hi - lo || 1, Y = v => y + (hi - v) / span * h, X = i => x + i * w / (you.length - 1);
  const pts = list => list.map((v, i) => [X(i), Y(v)]), path = p => 'M' + p.map(q => q.map(n => n.toFixed(1)).join(' ')).join('L');
  const a = pts(you), b = pts(mkt);
  return [path(a), path(b), a, b, Y];
}
