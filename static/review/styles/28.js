/* 賽車：你和大盤在同一條賽道 */
export default ({T, R, C, P, G, BG, pct, pabs, money, pick, versus}) => ({
  name: '賽車', backdrop: '#1f3d1c', use: ['duel', 'podium'],
  theme: {bg: '#e4f1dc', ink: '#1c1f26', card: '#ffffff', up: '#e63946', down: '#2f8f6b', acc: '#e63946', radius: 18},
  say: () => ({steps: '每一圈誰快？', stocks: '引擎和煞車'}),
  hero(d) {
    const track = 'M80 184H300Q350 184 350 244V324Q350 374 290 384L130 414Q70 426 70 484V594Q70 654 130 654H290Q350 654 350 714V752', win = d.lead != null && d.lead > 0, far = Math.min(.5, .14 + Math.abs(d.lead || 0) * .035), first = .94, last = first - far, you = win ? first : last, mkt = win ? last : first;
    const car = c => R(-18, -34, 36, 68, c, 14) + R(-13, -12, 26, 26, '#cfe8ff', 7) + [[-20, -22], [20, -22], [-20, 22], [20, 22]].map(q => R(q[0] - 6, q[1] - 9, 12, 18, '#15171c', 4)).join('');
    const go = (c, name, v, n, at) => G('along', `<g transform="rotate(90)">${car(c)}</g>`, {path: 'track', o: 'turn', at, dur: 3, n}) + G('along', R(-68, 30, 100, 32, '#fff', 12) + T(-18, 52, `${name} ${pct(v)}`, 15, '#1c1f26', {a: 'middle', mw: 92}), {path: 'track', at, dur: 3, n});
    let flag = ''; for (let i = 0; i < 8; i++) flag += R(311 + i * 10, 744 + i % 2 * 10, 10, 10, '#fff') + R(311 + i * 10, 754 - i % 2 * 10, 10, 10, '#111');
    return BG('#5aa453') + `<g data-still>${[[30, 260], [200, 300], [210, 520], [30, 720], [200, 720], [160, 250]].map(([x, y]) => C(x, y, 16, '#4a8f45') + C(x + 14, y + 8, 12, '#4a8f45')).join('')}<path id="track" d="${track}" fill="none" stroke="#4a4e57" stroke-width="78" stroke-linejoin="round"/>${P(track, 'none', 'stroke="#fff" stroke-width="3" stroke-dasharray="16 16"')}${flag}</g>`
      + R(16, 56, 358, 82, '#fff', 18) + T(36, 108, `${d.B}大賽車`, 28, '#1c1f26') + T(354, 107, d.range, 15, '#667', {a: 'end', w: 700})
      + (d.mkt == null ? '' : go('#3a86ff', '大盤', d.mkt, mkt, .4)) + go('#e63946', '你', d.you, you, .4)
      + G('pop', R(16, 778, 358, 44, '#1c1f26', 14) + T(195, 807, `${versus(d)}　總成績 ${money(d.total)}`, 16, '#ffd23f', {a: 'middle', mw: 334}), {at: 2.6, dur: .6});
  },
});
