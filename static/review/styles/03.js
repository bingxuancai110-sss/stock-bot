/* 報紙號外 */
export default ({T, N, R, C, G, L, P, BG, lines, pct, versus, pick, money}) => {
  const PAPER = '#f3ecdd', INK = '#1c1a17', RED = '#c4281c', GRN = '#14704a', S = {f: 'serif'}, rule = (y, h = 1.5) => R(16, y, 358, h, INK);
  const mast = (d, page) => BG(PAPER) + rule(56, 4) + T(195, 94, `台股 BOT ${d.week ? '週' : '月'}報`, 28, INK, {a: 'middle', ls: 6, ...S}) + rule(106) + T(16, 124, d.long, 11, INK, {w: 700}) + T(374, 124, page, 11, INK, {w: 700, a: 'end'}) + rule(132);
  return {
    name: '報紙號外', backdrop: '#2b2721', use: ['bars', 'podium'],
    theme: {bg: PAPER, ink: INK, card: '#fbf6ea', up: RED, down: GRN, onUp: RED, onDown: GRN, edge: INK, edgeW: 1.5, radius: 0, f: 'serif', acc: INK},
    say: d => ({steps: `${d.worst.v < 0 ? d.worst.l + '跌最深' : d.best.l + '賺最多'}`, stocks: d.up ? `${d.B}功臣榜` : `${d.B}戰犯榜`}),
    hero(d) {
      const c = d.up ? RED : GRN, [a, b, p, q, Y] = lines(d, 40, 548, 306, 118), e = p[p.length - 1], f = q[q.length - 1], above = e[1] <= f[1];
      const head = d.up ? (d.big ? `${d.B}大漲` : `${d.B}小勝`) : (d.big ? `${d.B}重挫` : `${d.B}小跌`);
      return mast(d, '第 1 版') + G('left', R(16, 146, 70, 26, RED) + T(51, 165, '號外', 15, '#fff', {a: 'middle', ...S}), {at: .2}) + T(16, 246, head, 74, INK, {mw: 356, ls: 2, ...S})
        + T(16, 306, pick(d, '賺進', '賠掉'), 34, INK, S) + N(96, 308, d.total, 54, c, {abs: 1, mw: 200}) + T(16, 362, d.lead == null ? '' : d.lead >= 0 ? '跑贏大盤' : '輸給大盤', 34, INK, S) + T(16, 404, both(d), 17, INK, {w: 700, mw: 220, ...S})
        + G('stamp', `<g transform="rotate(-12 304 386)">${C(304, 386, 54, 'none', `stroke="${c}" stroke-width="5"`)}${T(304, 390, pct(d.you), 27, c, {a: 'middle', mw: 92})}${T(304, 414, '你的報酬', 13, c, {a: 'middle', ...S})}</g>`, {at: 1.3, dur: .35, o: '304,386'})
        + rule(460) + T(16, 488, `圖一　${d.W}的走勢`, 14, INK, S) + R(16, 498, 358, 226, 'none', 0, `stroke="${INK}"`) + L(40, Y(0), 346, Y(0), INK, 1, 'stroke-dasharray="2 4"')
        + (d.mkt == null ? '' : G('draw', P(b, 'none', 'stroke="#8d877b" stroke-width="3"'), {at: .6, dur: 1.3}) + T(352, f[1] + (above ? 24 : -14), '大盤', 13, '#6f6a60', {a: 'end'}))
        + G('draw', P(a, 'none', `stroke="${INK}" stroke-width="5" stroke-linejoin="round"`), {at: .8, dur: 1.4}) + G('pop', C(e[0], e[1], 7, c), {at: 1.9}) + T(356, e[1] + (above ? -14 : 28), '你', 15, c, {a: 'end'})
        + p.slice(1).map((s, i) => T(s[0], 714, d.steps[i].s, 11, INK, {w: 700, a: 'middle', mw: 300 / d.steps.length})).join('') + T(195, 766, versus(d), 24, INK, {a: 'middle', ...S}) + rule(790, 4);
      function both() { return `大盤 ${pct(d.mkt)}，你 ${pct(d.you)}`; }
    },
  };
};
