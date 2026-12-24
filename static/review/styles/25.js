/* 黑板檢討會 */
export default ({T, N, R, L, P, G, BG, abs, money, short, pct, pick}) => {
  const W = '#f4f4ea', Y = '#ffe566', PINK = '#ffb3b3', GRN = '#a8e6c1', S = {f: 'serif'}, board = () => BG('#8a5a33') + `<g data-still>${R(12, 52, 366, 758, '#2f5d46', 8)}</g>`;
  return {
    name: '黑板', backdrop: '#3d2715', use: ['duel', 'bars'],
    theme: {ink: W, titleInk: W, card: '#376a51', up: '#e8776f', down: '#6cc495', onUp: PINK, onDown: GRN, soft: '#a9c9b8', acc: Y, f: 'serif', radius: 8, paint: board},
    say: () => ({steps: '跟大盤的對答案', stocks: '誰加分、誰扣分？'}),
    hero(d) {
      const n = d.steps.length, most = Math.max(...d.steps.map(s => Math.abs(s.v))) || 1, hi = Math.max(0, ...d.steps.map(s => s.v)) / most, lo = Math.max(0, ...d.steps.map(s => -s.v)) / most, unit = 118 / (hi + lo || 1), zero = 446 + hi * unit, gap = 312 / n, w = Math.min(52, gap - 14);
      const key = d.up ? d.best : d.worst, flow = Math.abs(d.to - d.from - d.total) > Math.max(1, Math.abs(d.total) * .02);
      return board() + T(195, 106, `今天檢討：${d.week ? '這一週' : '這個月'}`, 28, W, {a: 'middle', ...S}) + L(60, 122, 330, 122, W, 3, 'stroke-dasharray="14 3"') + T(40, 180, abs(d.from), 30, W, {mw: 140, ...S}) + T(195, 180, '→', 28, Y, {a: 'middle'}) + T(350, 180, abs(d.to), 30, W, {a: 'end', mw: 140, ...S}) + T(195, 214, flow ? '（中間有買有賣，不能直接相減）' : `${d.start}到現在`, 13, '#b8d8c8', {a: 'middle', w: 700})
        + N(195, 288, d.total, 56, Y, {a: 'middle', pre: '= ', mw: 316, ...S}) + G('draw', P('M52 308q140 22 292 -6', 'none', `stroke="${Y}" stroke-width="4" stroke-linecap="round"`), {at: 1.2, dur: .6})
        + T(40, 366, `重點①　${key.l}${pick(d, '賺最多', '最痛')}`, 22, PINK, {mw: 310, ...S}) + d.steps.map((s, i) => { const x = 39 + gap * i + (gap - w) / 2, hh = Math.max(4, Math.abs(s.v) / most * unit), up = s.v > 0; return G('growY', R(x, up ? zero - hh : zero, w, hh, up ? '#ffb3b322' : '#a8e6c122', 2, `stroke="${W}" stroke-width="3" stroke-dasharray="9 2"`), {at: .7 + i * .14, dur: .6, o: `${x},${zero}`}) + G('fade', T(x + w / 2, up ? zero - hh - 9 : zero + hh + 20, short(s.v), 14, up ? PINK : GRN, {a: 'middle', mw: gap - 4}), {at: 1 + i * .14}) + T(x + w / 2, 620, s.s, 15, W, {a: 'middle', w: 700, mw: gap - 6}); }).join('') + L(40, zero, 350, zero, W, 2)
        + T(40, 676, `重點②　${d.top.n} ${money(d.top.v)}`, 22, PINK, {mw: 310, ...S}) + T(40, 720, `重點③　大盤 ${pct(d.mkt)}，你 ${pct(d.you)}`, 22, PINK, {mw: 310, ...S}) + G('left', R(250, 780, 60, 12, '#fff', 4) + R(316, 780, 34, 12, Y, 4), {at: 1.6});
    },
  };
};
