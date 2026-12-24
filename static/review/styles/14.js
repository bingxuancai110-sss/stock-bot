/* 黑膠歌單 */
export default ({T, N, R, C, L, P, G, BG, money, top, both, pick, tone}) => ({
  name: '黑膠歌單', backdrop: '#2b2520', use: ['bars', 'bubbles'],
  theme: {bg: '#e9dcc3', ink: '#1f1d1b', card: '#f7efdf', up: '#d1495b', down: '#3a7d62', acc: '#d1495b', radius: 14},
  say: d => ({steps: '音量起伏', stocks: d.up ? '主打歌是？' : '走音的是？'}),
  hero(d) {
    const label = d.up ? '#d1495b' : '#2f6f5b', K = '#1f1d1b', list = top(d.stocks, 8), gap = Math.min(42, 322 / Math.max(1, list.length));
    return BG('#e9dcc3') + G('spin', C(195, 226, 166, K) + [148, 130, 112, 94].map(r => C(195, 226, r, 'none', 'stroke="#3a3733" stroke-width="2"')).join('') + P('M195 226L120 82A162 162 0 0 1 180 65Z', '#ffffff14') + P('M195 226L270 370A162 162 0 0 1 210 387Z', '#ffffff14') + C(195, 226, 72, label) + C(195, 170, 5, '#e9dcc3'), {n: 60, o: '195,226'})
      + `<g data-still>${T(195, 216, `${d.B}精選`, 17, '#fff', {a: 'middle'})}${N(195, 246, d.total, 24, '#fff', {a: 'middle', mw: 126})}${C(195, 264, 6, '#e9dcc3')}</g>`
      + G('turn', C(356, 90, 16, '#8a8072') + P('M356 90L338 220L300 262', 'none', 'stroke="#8a8072" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"') + R(284, 252, 26, 18, '#5d554a', 4, 'transform="rotate(-46 297 261)"'), {o: '356,90', n: -34, at: .2, dur: .9})
      + T(28, 440, pick(d, 'A 面　賺錢金曲排行', 'B 面　虧損金曲排行'), 22, K) + list.map((s, i) => { const y = 482 + i * gap; return G('left', T(30, y, String(i + 1).padStart(2, '0'), 16, label) + T(72, y, s.n + (i ? '' : ' ♫'), 20, K, {w: 700, mw: 170}) + T(360, y, money(s.v), 19, tone(s.v), {a: 'end', mw: 120}) + L(72, y + 13, 360, y + 13, K, 1, 'opacity=".18"'), {at: .5 + i * .1, dur: .35, n: 30}); }).join('')
      + T(195, 822, `${d.range}　${both(d)}`, 14, K, {a: 'middle', w: 700, mw: 350});
  },
});
