/* 登山健行：山路就是走勢 */
export default ({T, N, R, C, L, P, G, BG, grad, abs, short, pabs, pct, both, pick, tone}) => ({
  name: '登山健行', backdrop: '#33264a', use: ['blocks', 'podium'],
  theme: {bg: '#ffe7c9', ink: '#4a2c3a', card: '#fffaf2', up: '#e2583e', down: '#4f7f68', acc: '#5d4a6e', radius: 20},
  say: () => ({steps: '哪一段最陡？', stocks: '誰拉你、誰拖你？'}),
  hero(d) {
    const v = d.path, lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1, n = v.length, X = i => 34 + i * 318 / (n - 1), pts = v.map((q, i) => [X(i), 380 + (hi - q) / span * 270]), road = 'M' + pts.map(p => p.map(z => z.toFixed(1)).join(' ')).join('L');
    const c = d.up ? '#d63030' : '#0f7a4d';
    return grad('dusk', ...(d.up ? ['#9fd8f2', '#fff3d8'] : ['#ffd9a0', '#ffeed8'])) + BG('url(#dusk)') + C(312, 150, 42, d.up ? '#ffc93c' : '#ff8c5a') + T(28, 98, `${d.B}健行`, 34, '#4a2c3a') + T(28, 138, d.up ? '一路往上' : '一路下坡', 34, '#4a2c3a')
      + `<g data-still>${P('M0 420L80 300L150 380L250 270L390 420V844H0Z', d.up ? '#a9cfa4' : '#c9a4b8')}</g>`
      + G('growY', P(`M0 ${pts[0][1] + 24}L${pts.map(p => p.map(z => z.toFixed(1)).join(' ')).join('L')}L390 ${pts[n - 1][1] + 16}V844H0Z`, d.up ? '#4f7d58' : '#5d4a6e'), {at: 0, dur: .9, o: '0,844'})
      + G('fade', `<path id="trail" d="${road}" fill="none" stroke="#fff" stroke-width="5" stroke-dasharray="2 10" stroke-linecap="round"/>`, {at: .8})
      + pts.map(([x, y], i) => { if (!i) return G('pop', C(x, y, 7, '#fff'), {at: .8}); const s = d.steps[i - 1], w = 82, down = s.v < 0, lx = Math.max(8, Math.min(300, x - w / 2)), ly = down ? y + 16 : i === n - 1 ? y - 116 : y - 60; return G('pop', C(x, y, 8, '#fff') + R(lx, ly, w, 42, '#fff', 14) + T(lx + w / 2, ly + 17, s.s, 12, '#4a2c3a', {a: 'middle', w: 700, mw: 74}) + T(lx + w / 2, ly + 35, short(s.v), 15, tone(s.v), {a: 'middle', mw: 74}), {at: .9 + i * .2, o: `${x},${y}`}); }).join('')
      + G('along', G('bob', C(0, -36, 10, '#ffd23f') + `<path d="M0 -26V-4M0 -18L-12 -8M0 -18L13 -12L18 12M0 -4L-9 14M0 -4L10 14" stroke="#ffd23f" stroke-width="5" fill="none" stroke-linecap="round" transform="translate(0 -14)"/>`, {n: 2, o: '0,0'}), {path: 'trail', at: 1, dur: 2.6, n: 1})
      + N(195, 786, d.total, 38, '#fff', {a: 'middle', abs: 1, pre: pick(d, '爬升 ', '下降 '), mw: 350}) + T(195, 816, both(d), 15, d.up ? '#e9f7d8' : '#ffd9a0', {a: 'middle', w: 700});
  },
});
