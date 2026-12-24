/* 捷運路線：每一天是一站 */
export default ({T, R, C, P, G, BG, abs, money, pabs, pct, pick, tone}) => ({
  name: '捷運路線', backdrop: '#07365f', use: ['duel', 'bars'],
  theme: {bg: '#eef3f6', ink: '#1b2a33', card: '#ffffff', up: '#e5383b', down: '#0f8a5e', acc: '#0a5ea8', radius: 20},
  say: () => ({steps: '每一站跑贏大盤嗎？'}),
  hero(d) {
    const line = d.up ? '#d9363e' : '#0a5ea8', K = '#1b2a33', n = d.steps.length, gap = Math.min(130, 520 / n), y0 = 226, most = Math.max(...d.steps.map(s => Math.abs(s.v))) || 1;
    const pts = [[90, y0]]; d.steps.forEach((s, i) => pts.push([90 + (i % 2 ? 0 : 70), y0 + gap * (i + 1)]));
    const road = 'M' + pts.map((p, i) => i ? `${pts[i - 1][0]} ${p[1] - gap * .7}L${p[0]} ${p[1] - gap * .3}L${p[0]} ${p[1]}` : p.join(' ')).join('L');
    const stop = (x, y, l, dt, v, i) => { const big = i && Math.abs(v) === most; return G('pop', C(x, y, big ? 21 : 14, '#fff', `stroke="${big ? '#ffb02e' : K}" stroke-width="${big ? 8 : 5}"`), {at: .3 + i * .22, dur: .5}) + G('fade', T(x + 36, y - 8, l + (dt ? '　' + dt : ''), 15, '#667680', {w: 700}) + (i ? T(x + 36, y + (big ? 28 : 22), money(v), big ? 38 : 28, tone(v), {mw: 350 - x - 36}) : T(x + 36, y + 20, '出發', 24, K)), {at: .4 + i * .22}); };
    return BG('#fbfbf8') + `<g data-still>${R(0, 0, 390, 170, line)}</g>` + T(28, 98, d.up ? '台股上行線' : '台股下行線', 38, '#fff') + T(28, 138, `${d.B}停靠站　${d.range}`, 16, '#fff', {w: 700, op: .85})
      + G('draw', `<path id="road" d="${road}" fill="none" stroke="${line}" stroke-width="18" stroke-linejoin="round" stroke-linecap="round"/>`, {at: .2, dur: 1.7})
      + stop(...pts[0], d.week ? '上週五' : '上個月底', '', 0, 0) + d.steps.map((s, i) => stop(...pts[i + 1], s.l, d.week ? s.dt : s.dt, s.v, i + 1)).join('')
      + R(20, 778, 350, 44, '#eaf0f3', 22) + T(195, 806, `${d.W}${pick(d, '上升', '下降')} ${abs(d.total)}　大盤 ${pct(d.mkt)}`, 16, K, {a: 'middle', w: 700, mw: 326});
  },
});
