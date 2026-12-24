/* 成績單 */
export default ({T, N, R, C, P, G, BG, pct, pabs, pick}) => {
  const RED = '#d62828', BLUE = '#1d6fb8', K = '#243042', S = {f: 'serif'}, grade = (v, a, b, c) => v == null ? '缺' : v >= a ? '優' : v >= b ? '甲' : v >= c ? '乙' : '丙';
  return {
    name: '成績單', backdrop: '#17392b', use: ['rows', 'bars'],
    theme: {bg: '#fffdf3', ink: K, card: '#ffffff', edge: '#d9d3bf', edgeW: 1.5, radius: 10, f: 'serif', up: RED, down: '#0f8a5e'},
    say: () => ({steps: '每次小考', stocks: '各科成績'}),
    hero(d) {
      const all = d.ups + d.downs, hit = all ? d.ups / all * 100 : null, good = d.steps.filter(s => s.v > 0).length, total = grade(d.you, 5, .5, -2);
      const rows = [['獲利', grade(d.you, 5, .5, -2), pct(d.you)], ['跟大盤比', grade(d.lead, 3, 0, -2), d.lead == null ? '—' : (d.lead >= 0 ? '贏 ' : '輸 ') + pabs(d.lead)], ['選股', grade(hit, 80, 50, 30), `${all} 檔對 ${d.ups} 檔`], ['出席', grade(good / d.steps.length * 100, 80, 50, 30), d.week ? `${d.steps.length} 天賺 ${good} 天` : `${d.steps.length} 週賺 ${good} 週`]];
      const say = d.up ? (d.lead >= 0 ? ['賺錢又贏大盤，', `${d.top.n}表現最好，`, '繼續保持！'] : ['有賺就是進步，', '不過大盤漲更多，', `${d.NX}再追上去。`]) : (d.lead >= 0 ? ['大盤更差，', '你守得比較穩，', `${d.NX}再加油。`] : [`${d.worst.l}跌太多，`, `${d.top.n}要多注意，`, `${d.NX}加油。`]);
      const color = g => g === '丙' ? RED : g === '乙' ? '#c26a00' : BLUE;
      return BG('#2f6b52') + `<g data-still>${R(20, 56, 350, 756, '#fffdf3', 10)}</g>` + T(195, 112, '投資成績單', 34, K, {a: 'middle', ls: 6, ...S}) + T(195, 138, `${d.year} 年 ${d.month} 月　${d.range}`, 13, '#77808f', {a: 'middle', w: 700}) + R(40, 156, 310, 3, K)
        + G('stamp', `<g transform="rotate(-10 288 248)">${C(288, 248, 62, 'none', `stroke="${color(total)}" stroke-width="6"`)}${T(288, 273, total, 70, color(total), {a: 'middle', ...S})}</g>`, {at: 1.2, dur: .35, o: '288,248'})
        + T(44, 222, '總分', 18, K) + N(44, 276, d.total, 46, K, {ls: -2, mw: 172})
        + rows.map(([a, g, n], i) => { const y = 368 + i * 66; return R(40, y - 34, 310, 1.5, K) + T(44, y + 6, a, 22, K, S) + G('pop', T(190, y + 8, g, 30, color(g), {a: 'middle', ...S}), {at: .5 + i * .16}) + T(346, y + 4, n, 15, K, {a: 'end', w: 700, mw: 124}); }).join('')
        + R(40, 602, 310, 1.5, K) + T(44, 638, '老師評語', 14, '#77808f', {w: 700}) + say.map((t, i) => G('left', T(44, 680 + i * 36, t, 23, RED, {mw: 300, ...S}), {at: 1.4 + i * .3, n: 20})).join('');
    },
  };
};
