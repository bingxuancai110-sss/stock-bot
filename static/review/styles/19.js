/* 心情溫度計 */
export default ({T, N, R, C, L, P, G, BG, grad, pct, pick, tone, sun}) => ({
  name: '心情溫度計', backdrop: '#22365c', use: ['duel', 'bubbles'],
  theme: d => d.up ? {bg: '#fff0dc', ink: '#6b2412', card: '#ffffff', up: '#f2542d', down: '#4b8f8c', acc: '#f2542d', radius: 26} : {bg: '#dfeaff', ink: '#16325c', card: '#ffffff', up: '#f2706b', down: '#3a8f86', acc: '#2b6cd4', radius: 26},
  say: d => ({steps: d.week ? '每天冷還是熱？' : '每週冷還是熱？', stocks: d.up ? '誰最燙？' : '誰最冰？'}),
  hero(d) {
    const K = d.up ? '#6b2412' : '#16325c', c = d.up ? '#f2542d' : '#2b6cd4', far = Math.max(Math.abs(d.you || 0), Math.abs(d.mkt || 0)), top = [2, 5, 10, 20, 40, 100].find(q => q >= far) || Math.ceil(far / 100) * 100, Y = v => 380 - v / top * 170, y = Y(d.you || 0), ym = Y(d.mkt || 0);
    const close = d.mkt != null && Math.abs(y - ym) < 40, yy = close ? (y <= ym ? y - 14 : y + 14) : y, my = close ? (y <= ym ? yy + 42 : yy - 42) : ym;
    const flake = (x, y, i) => G('snow', [0, 60, 120].map(a => `<g transform="rotate(${a} ${x} ${y})">${L(x - 12, y, x + 12, y, '#fff', 4, 'stroke-linecap="round"')}</g>`).join(''), {n: i, o: `${x},${y}`});
    return grad('th', ...(d.up ? ['#ffe2b0', '#ffb38a'] : ['#dfeeff', '#a9c8f2'])) + BG('url(#th)') + (d.up ? sun(322, 168, 30) : [[250, 130], [330, 150], [290, 210], [214, 230], [350, 260]].map((p, i) => flake(...p, i)).join('')) + T(28, 94, `${d.W}心情溫度`, 36, K) + T(28, 134, d.up ? (d.big ? '熱到冒煙' : '暖暖的') : d.big ? '跌到結冰' : '有點涼', 36, c)
      + `<g data-still>${R(70, 176, 58, 540, '#fff', 29)}${C(99, 732, 52, '#fff')}${C(99, 732, 38, c)}</g>` + G('growY', R(86, y, 26, 736 - y, c, 13), {at: .3, dur: 1.6, o: '99,736'})
      + [1, .5, 0, -.5, -1].map(q => L(132, Y(q * top), 148, Y(q * top), K, 3)).join('') + [1, 0, -1].map(q => T(154, Y(q * top) + 5, q ? pct(q * top).replace('.0', '') : '0', 13, K, {w: 700, op: .7})).join('')
      + (d.mkt == null ? '' : L(56, ym, 142, ym, K, 3, 'stroke-dasharray="6 5"') + G('right', T(204, my + 6, `大盤 ${pct(d.mkt)}`, 20, K, {w: 700, mw: 170}), {at: 1.2})) + G('right', T(204, yy + 10, `你 ${pct(d.you)}`, 32, c, {mw: 172}), {at: 1.5})
      + T(364, 662, `${d.W}${pick(d, '多出', '少掉')}的`, 15, K, {a: 'end', w: 700}) + N(364, 716, d.total, 50, tone(d.total), {a: 'end', ls: -2, mw: 206}) + T(364, 748, d.range, 14, K, {a: 'end', w: 700, op: .7});
  },
});
