/* 球賽轉播：你對大盤 */
export default ({T, N, R, C, L, P, G, BG, pct, short, pick}) => {
  const DK = '#14213d', WT = '#fffdf8', court = () => BG('#f6a44a') + `<g data-still>${Array.from({length: 14}, (_, i) => R(0, i * 62, 390, 1.5, '#e8922f')).join('')}${C(195, 560, 120, 'none', `stroke="${WT}" stroke-width="4" opacity=".55"`)}${R(0, 558, 390, 4, WT, 0, 'opacity=".55"')}</g>`;
  return {
    name: '球賽轉播', backdrop: '#5e3510', use: ['duel', 'podium'],
    theme: {ink: DK, card: WT, up: '#e5383b', down: '#0f9d63', acc: '#ff6b57', radius: 22, paint: court},
    say: d => ({steps: '每一節誰贏？', stocks: d.up ? `${d.B}最佳球員` : `${d.B}最拖累`}),
    hero(d) {
      const n = d.steps.length, w = (328 - (n - 1) * 8) / n, win = d.lead != null && d.lead > 0, one = v => v == null ? '—' : pct(v).replace('%', '');
      const score = (x, name, v, c, at) => T(x, 210, name, 24, WT, {a: 'middle'}) + G('pop', T(x, 312, one(v), 76, c, {a: 'middle', ls: -3, mw: 146}), {at, dur: .7}) + T(x, 346, '%', 22, c, {a: 'middle'});
      return court() + G('left', P('M20 74H320L352 102L320 130H20Z', DK) + T(40, 112, `${d.B}賽果`, 26, WT) + T(306, 111, d.range, 15, '#ffd23f', {a: 'end', w: 700}), {at: .05, n: 340})
        + R(14, 162, 362, 276, DK, 24) + score(105, '你', d.you, win ? '#ffd23f' : '#ff8d7a', .35) + score(285, '大盤', d.mkt, WT, .5) + R(194, 190, 2, 180, '#ffffff30')
        + G('pop', R(105, 378, 180, 44, '#ffd23f', 22) + T(195, 408, d.lead == null ? '單人賽' : Math.abs(d.lead) < .05 ? '平手' : win ? '你贏了' : '大盤贏', 22, DK, {a: 'middle'}), {at: 1.1, dur: .7})
        + R(14, 464, 362, 120, WT, 22) + T(34, 500, `${d.W}總得分`, 17, DK, {w: 700}) + N(358, 556, d.total, 56, d.up ? '#d52b2f' : '#0f7a4d', {a: 'end', ls: -2, mw: 320})
        + R(14, 606, 362, 196, WT, 22) + T(34, 640, '單節比分', 17, DK, {w: 700})
        + d.steps.map((s, i) => { const x = 31 + i * (w + 8); return G('up', R(x, 658, w, 124, s.v > 0 ? '#e5383b' : s.v < 0 ? '#0f9d63' : '#8893a6', 14) + T(x + w / 2, 692, s.s, 16, WT, {a: 'middle', mw: w - 8}) + T(x + w / 2, 744, short(s.v), 22, WT, {a: 'middle', mw: w - 8}), {at: .8 + i * .12}); }).join('');
    },
  };
};
