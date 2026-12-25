/* 第二頁「每一天」和第三頁「每一檔」：排法有好幾種，顏色和裝飾由風格決定。 */
import * as k from './kit.js?v=1';
const {T, R, C, L, P, G, N, BG, money, short, pct} = k;

const six = hex => hex.length < 7 ? '#' + [...hex.slice(1)].map(c => c + c).join('') : hex;
const lum = hex => { const n = parseInt(six(hex).slice(1, 7), 16); return ((n >> 16) * .3 + (n >> 8 & 255) * .59 + (n & 255) * .11) / 255; };
const mix = (a, b, u) => { const p = s => [1, 3, 5].map(i => parseInt(six(s).slice(i, i + 2), 16)), A = p(a), B = p(b); return '#' + A.map((v, i) => Math.round(v + (B[i] - v) * u).toString(16).padStart(2, '0')).join(''); };

function look(style, d) {
  const t = typeof style.theme === 'function' ? style.theme(d) : style.theme, dark = lum(t.card) < .5;
  return {f: '', acc: t.ink, up: k.UP, down: '#0f8a5e', soft: mix(t.ink, t.card, .4), radius: 18, onUp: dark ? k.glow(1) : k.UP, onDown: dark ? k.glow(-1) : k.DOWN, titleInk: t.ink, cardInk: t.ink, ...t};
}
const paper = (d, t, title, sub) => {
  const o = t.f ? {f: t.f} : {};
  return (t.paint ? t.paint(d) : BG(t.bg)) + T(28, 104, title, 38, t.titleInk, {...o, mw: 334}) + T(28, 136, sub, 16, t.titleInk, {w: 700, op: .75, mw: 334, ...o});
};
const card = (t, x, y, w, h, fill = t.card, r = t.radius) => R(x, y, w, h, fill, r, t.edge ? `stroke="${t.edge}" stroke-width="${t.edgeW || 3}"` : '');
const col = (t, v) => v > 0 ? t.onUp : v < 0 ? t.onDown : t.soft;
const solid = (t, v) => v > 0 ? t.up : v < 0 ? t.down : t.soft;

/* ── 每一天（月度是每一週）── */
const STEPS = {
  /* 面積比大小：一整疊色塊，越高錢越多 */
  blocks(d, t, o) {
    const gap = 8, H = 626, low = 74, n = d.steps.length, sum = d.steps.reduce((a, s) => a + Math.abs(s.v), 0) || 1;
    let y = 164, h = '';
    const free = H - n * low - gap * (n - 1);
    d.steps.forEach((s, i) => {
      const hh = low + free * Math.abs(s.v) / sum, big = Math.abs(s.v) === Math.max(...d.steps.map(q => Math.abs(q.v)));
      h += G('growX', R(14, y, 362, hh, solid(t, s.v), t.radius), {at: .15 + i * .14, dur: .55, o: `14,${y}`})
        + T(32, y + 34, s.l, 23, '#fff', o) + T(32, y + 56, `${s.dt}　你 ${pct(s.you)}`, 13, '#fff', {w: 700, op: .85, mw: 140, ...o})
        + N(358, y + hh / 2 + (big ? 20 : 14), s.v, big ? 54 : 34, '#fff', {a: 'end', mw: 178, ls: -1, ...o});
      y += hh + gap;
    });
    return h;
  },
  /* 每天一張卡：金額、橫條、當天和大盤 */
  rows(d, t, o) {
    const n = d.steps.length, hh = Math.min(150, (636 - (n - 1) * 10) / n), most = Math.max(...d.steps.map(s => Math.abs(s.v))) || 1;
    return d.steps.map((s, i) => {
      const y = 162 + i * (hh + 10), w = 318 * Math.abs(s.v) / most, m = y + hh / 2;
      return card(t, 14, y, 362, hh) + T(34, m - 14, s.l, 22, t.cardInk, o) + T(34, m + 8, s.dt, 13, t.soft, {w: 700, ...o})
        + N(356, m + 4, s.v, 38, col(t, s.v), {a: 'end', mw: 220, ls: -1, ...o})
        + R(34, y + hh - 26, 318, 9, t.soft, 5, 'opacity=".18"') + G('growX', R(34, y + hh - 26, Math.max(6, w), 9, solid(t, s.v), 5), {at: .4 + i * .15, dur: .7, o: `34,${y}`});
    }).join('');
  },
  /* 上下長條，下面一條走勢 */
  bars(d, t, o) {
    const n = d.steps.length, most = Math.max(...d.steps.map(s => Math.abs(s.v))) || 1, gap = 326 / n, w = Math.min(54, gap - 12);
    const hi = Math.max(0, ...d.steps.map(s => s.v)) / most, lo = Math.max(0, ...d.steps.map(s => -s.v)) / most, unit = 250 / (hi + lo || 1), zero = 214 + hi * unit;
    let h = card(t, 14, 160, 362, 366);
    d.steps.forEach((s, i) => {
      const x = 32 + gap * i + (gap - w) / 2, hh = Math.max(4, Math.abs(s.v) / most * unit), y = s.v >= 0 ? zero - hh : zero;
      h += G('growY', R(x, y, w, hh, solid(t, s.v), Math.min(10, t.radius)), {at: .3 + i * .13, dur: .65, o: `${x},${zero}`})
        + G('fade', T(x + w / 2, s.v >= 0 ? y - 9 : y + hh + 20, short(s.v), 15, col(t, s.v), {a: 'middle', mw: gap - 2, ...o}), {at: .7 + i * .13})
        + T(x + w / 2, 508, s.s, 14, t.cardInk, {a: 'middle', w: 700, mw: gap - 4, ...o});
    });
    return h + L(28, zero, 362, zero, t.soft, 2) + trend(d, t, o, 538, 262);
  },
  /* 你和大盤，每天誰贏 */
  duel(d, t, o) {
    const n = d.steps.length, hh = Math.min(146, (636 - (n - 1) * 10) / n), most = Math.max(...d.steps.flatMap(s => [Math.abs(s.you), Math.abs(s.mkt)])) || 1;
    return d.steps.map((s, i) => {
      const y = 162 + i * (hh + 10), win = s.you > s.mkt, m = y + hh * .42, row = (name, v, at, c) => {
        const w = Math.max(3, Math.abs(v) / most * 84);
        return T(34, at + 14, name, 14, t.cardInk, {w: 700, ...o}) + G('growX', R(v >= 0 ? 200 : 200 - w, at, w, 17, c, 8), {at: .35 + i * .14, dur: .6, o: `200,${at}`}) + T(356, at + 15, pct(v), 16, col(t, v), {a: 'end', ...o});
      };
      return card(t, 14, y, 362, hh) + T(34, y + 28, s.l, 20, t.cardInk, o) + T(34 + k.width(s.l, 20) + 10, y + 28, s.dt, 13, t.soft, {w: 700, ...o})
        + R(278, y + 10, 82, 26, win ? t.up : t.soft, 13) + T(319, y + 28, win ? '你贏' : '大盤贏', 14, '#fff', {a: 'middle', ...o})
        + row('你', s.you, m, t.acc) + row('大盤', s.mkt, m + Math.min(34, hh * .27), mix(t.cardInk, t.card, .55)) + L(200, m - 4, 200, m + Math.min(34, hh * .27) + 21, t.cardInk, 1.5, 'opacity=".5"');
    }).join('');
  },
  /* 一張大走勢，下面每天一格 */
  line(d, t, o) {
    const n = d.steps.length, w = (362 - (n - 1) * 8) / n;
    return trend(d, t, o, 160, 400) + d.steps.map((s, i) => {
      const x = 14 + i * (w + 8);
      return G('pop', card(t, x, 574, w, 132, solid(t, s.v), Math.min(16, t.radius)) + T(x + w / 2, 610, s.s, 17, '#fff', {a: 'middle', mw: w - 8, ...o}) + T(x + w / 2, 650, short(s.v), 24, '#fff', {a: 'middle', mw: w - 12, ...o}) + T(x + w / 2, 682, pct(s.you), 14, '#fff', {a: 'middle', w: 700, mw: w - 10, ...o}), {at: .5 + i * .1});
    }).join('') + card(t, 14, 720, 362, 78) + T(195, 767, d.steps.length > 1 ? `最好 ${d.best.l} ${short(d.best.v)}　最差 ${d.worst.l} ${short(d.worst.v)}` : `${d.best.l} ${money(d.best.v)}`, 18, t.cardInk, {a: 'middle', mw: 330, ...o});
  },
};
/* 累計走勢：起點是 0，粗線是你、細線是大盤 */
function trend(d, t, o, y, h) {
  const [a, b, p, q, Y] = k.lines(d, 40, y + 62, 246, h - 110), end = p[p.length - 1], far = q[q.length - 1];
  let ya = end[1] + 6, yb = far[1] + 6;
  if (Math.abs(ya - yb) < 34) { const mid = (ya + yb) / 2, dir = ya <= yb ? 1 : -1; ya = mid - 17 * dir; yb = mid + 17 * dir; }
  const tag = (yy, name, v, c) => T(300, yy - 6, name, 13, c, {w: 700, ...o}) + T(300, yy + 11, pct(v), 17, c, {mw: 68, ...o});
  return card(t, 14, y, 362, h) + T(34, y + 34, k.versus(d), 20, t.cardInk, {mw: 320, ...o}) + L(34, Y(0), 292, Y(0), t.soft, 1.5, 'stroke-dasharray="3 5"')
    + (d.mkt == null ? '' : G('draw', P(b, 'none', `stroke="${t.soft}" stroke-width="3" stroke-linejoin="round"`), {at: .5, dur: 1.2}) + tag(yb, '大盤', d.mkt, t.soft))
    + G('draw', P(a, 'none', `stroke="${col(t, d.you)}" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"`), {at: .7, dur: 1.3}) + G('pop', C(end[0], end[1], 8, col(t, d.you)), {at: 1.7, o: `${end[0]},${end[1]}`}) + tag(ya, '你', d.you, col(t, d.you));
}

/* ── 每一檔 ── */
const STOCKS = {
  tree(d, t, o) {
    const items = k.top(d.stocks, 9), most = Math.abs(items[0].v);
    return k.squares([...items].sort((a, b) => Math.abs(b.v) - Math.abs(a.v)), 11, 158, 368, 588).map(([s, x, y, w, h], i) => {
      const deep = .35 * (1 - Math.abs(s.v) / most), c = mix(solid(t, s.v), '#ffffff', deep * .5), cx = x + 14, big = Math.min(44, w / 4.2, h / 3.2), v = Math.min(30, w / 5, h / 4.4);
      return G('pop', R(x + 3, y + 3, w - 6, h - 6, c, Math.min(16, t.radius), t.edge ? `stroke="${t.edge}" stroke-width="2"` : '')
        + (h > 40 && w > 46 ? T(cx, y + 8 + big, s.n, big, '#fff', {mw: w - 26, ...o}) + T(cx, y + 14 + big + v, short(s.v), v, '#fff', {mw: w - 26, w: 700, ...o}) + (h > 130 && s.p != null ? T(cx, y + h - 20, `股價 ${pct(s.p)}`, 15, '#fff', {mw: w - 26, w: 700, op: .9, ...o}) : '')
          : T(x + w / 2, y + h / 2 + 5, k.cut(s.n, 4), 11, '#fff', {a: 'middle', mw: w - 8, ...o})), {at: .15 + i * .07, dur: .55, o: `${x + w / 2},${y + h / 2}`});
    }).join('');
  },
  bars(d, t, o) {
    const items = k.top(d.stocks, 10), n = items.length, hh = Math.min(62, 566 / n), most = Math.max(...items.map(s => Math.abs(s.v))) || 1;
    const both = items.some(s => s.v > 0) && items.some(s => s.v < 0), zero = both ? 205 : items[0].v > 0 ? 126 : 364, room = both ? 78 : 146;
    return card(t, 14, 158, 362, n * hh + 28) + items.map((s, i) => {
      const y = 172 + i * hh, w = Math.max(4, Math.abs(s.v) / most * room), left = s.v < 0;
      return T(30, y + hh / 2 + 6, s.n, 17, t.cardInk, {mw: 92, ...o}) + G('growX', R(left ? zero - w : zero, y + hh * .2, w, hh * .6, solid(t, s.v), Math.min(8, t.radius)), {at: .3 + i * .07, dur: .6, o: `${zero},${y}`})
        + T(left && !both ? zero - w - 8 : both ? 360 : zero + w + 8, y + hh / 2 + 6, short(s.v), 17, col(t, s.v), {a: left || both ? 'end' : 'start', mw: both ? 74 : 86, ...o});
    }).join('') + (both ? L(zero, 172, zero, 172 + n * hh, t.soft, 1.5) : '');
  },
  bubbles(d, t, o) {
    const items = k.top(d.stocks, 9);
    const balls = items.map((s, i) => ({s, r: Math.max(27, Math.min(118, Math.sqrt(Math.abs(s.v)) / Math.sqrt(items.reduce((a, q) => a + Math.abs(q.v), 0)) * 176)), x: 195 + Math.cos(i * 2.4) * 40 * (i > 0), y: 452 + Math.sin(i * 2.4) * 60 * (i > 0)}));
    for (let turn = 0; turn < 260; turn++) {
      for (const a of balls) {
        a.x += (195 - a.x) * .012; a.y += (452 - a.y) * .006;
        for (const b of balls) {
          if (a === b) continue;
          const dx = b.x - a.x || .1, dy = b.y - a.y || .1, dist = Math.hypot(dx, dy), over = a.r + b.r + 5 - dist;
          if (over > 0) { const m = over / dist / 2; a.x -= dx * m; a.y -= dy * m; b.x += dx * m; b.y += dy * m; }
        }
        a.x = Math.max(a.r + 12, Math.min(378 - a.r, a.x)); a.y = Math.max(160 + a.r, Math.min(748 - a.r, a.y));
      }
    }
    return balls.map(({s, r, x, y}, i) => G('bob', G('pop', C(x, y, r, solid(t, s.v), t.edge ? `stroke="${t.edge}" stroke-width="3"` : '') + C(x - r * .35, y - r * .4, r * .16, '#fff', 'opacity=".35"')
      + T(x, y - r * .02, s.n, Math.min(34, r * .42), '#fff', {a: 'middle', mw: r * 1.6, ...o}) + T(x, y + r * .42, short(s.v), Math.min(26, r * .34), '#fff', {a: 'middle', mw: r * 1.5, w: 700, ...o}), {at: .1 + i * .08, dur: .8, o: `${x},${y}`}), {n: 2 + i % 3, o: '0,0'})).join('');
  },
  /* 頒獎台：影響最大的三檔，其他排在下面 */
  podium(d, t, o) {
    const [a, b, c] = d.stocks, rest = k.top(d.stocks.slice(3), 6), spots = [[b, 14, 296, 2], [a, 136, 246, 1], [c, 258, 326, 3]].filter(q => q[0]), foot = 496;
    let h = spots.map(([s, x, y, no], i) => G('up', card(t, x, y, 118, foot - y, solid(t, s.v), 16) + T(x + 59, y + 52, no, 40, '#fff', {a: 'middle', op: .55, ...o}) + T(x + 59, y + 88, s.n, 24, '#fff', {a: 'middle', mw: 102, ...o}) + T(x + 59, y + 120, short(s.v), 22, '#fff', {a: 'middle', mw: 102, ...o})
      + (y < 300 && s.p != null ? T(x + 59, y + 148, `股價 ${pct(s.p)}`, 13, '#fff', {a: 'middle', w: 700, mw: 104, ...o}) : ''), {at: .2 + [1, 2, 0][i] * .18, dur: .6, n: 140})).join('');
    const hh = 40;
    if (rest.length) h += card(t, 14, 510, 362, rest.length * hh + 20) + rest.map((s, i) => T(34, 510 + 37 + i * hh, s.n, 18, t.cardInk, {mw: 180, w: 700, ...o}) + T(356, 510 + 37 + i * hh, money(s.v), 18, col(t, s.v), {a: 'end', mw: 130, ...o})).join('');
    return h;
  },
};

export function build(style, d) {
  const t = look(style, d), o = t.f ? {f: t.f} : {}, [steps, stocks] = style.use;
  const say = style.say ? style.say(d) : {}, pages = [() => style.hero(d)];
  if (d.steps.length > 1) pages.push(() => paper(d, t, say.steps || pick(d), (d.week ? '每天' : '每一週') + (steps === 'duel' ? '你和大盤誰贏' : '賺賠多少')) + STEPS[steps](d, t, o));
  if (d.stocks.length) pages.push(() => paper(d, t, say.stocks || (d.up ? '誰幫你賺最多？' : '誰讓你賠最多？'), '紅色是賺，綠色是賠') + STOCKS[stocks](d, t, o)
    + T(195, stocks === 'podium' || stocks === 'bars' ? 790 : 772, `${d.stocks.length} 檔裡　賺 ${d.ups} 檔　賠 ${d.downs} 檔`, 18, t.titleInk, {a: 'middle', mw: 340, ...o})
    + (Math.abs(d.raw.gap || 0) > Math.max(500, d.to * .005) ? T(195, 812, '補記的買賣算在總數裡，沒有分到各檔', 12, t.titleInk, {a: 'middle', w: 700, op: .75, ...o}) : ''));
  return pages;
}
const pick = d => d.up ? (d.week ? '哪一天賺最多？' : '哪一週賺最多？') : (d.week ? '哪一天最痛？' : '哪一週最痛？');
