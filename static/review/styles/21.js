/* 便當盒：格子越大，金額越多 */
export default ({T, N, R, C, G, BG, top, money, squares, pick, both}) => ({
  name: '便當', backdrop: '#5a3a10', use: ['rows', 'podium'],
  theme: {bg: '#ffe9b0', ink: '#5a2d0c', card: '#fffaf0', up: '#e0532f', down: '#4c9a5b', acc: '#7a2e1d', radius: 22},
  say: d => ({steps: d.week ? '每天的便當' : '每週的便當', stocks: d.up ? '最大塊的主菜' : '最苦的一道菜'}),
  hero(d) {
    const food = ['#ffe8a3', '#ffb4a2', '#b5e2a0', '#fff1d0', '#ffd6a5', '#d8c3f0', '#bfe3f2'], items = top(d.side, 7), more = d.stocks.length - d.side.length;
    return BG('#f2c14e') + T(28, 98, `${d.B}${pick(d, '賺錢', '虧損')}便當`, 36, '#5a2d0c') + T(28, 132, pick(d, '格子越大，賺越多', '格子越大，虧越多'), 17, '#5a2d0c', {w: 700}) + `<g data-still>${R(16, 152, 358, 596, '#7a2e1d', 34)}${R(28, 164, 334, 572, '#2b1a16', 24)}</g>`
      + squares(items, 32, 168, 326, 564).map(([s, x, y, w, h], i) => { const a = Math.min(46, w / 4, h / 3.2), b = Math.min(34, w / 5, h / 4.2), cx = x + w / 2, cy = y + h / 2; return G('pop', R(x + 4, y + 4, w - 8, h - 8, food[i], Math.min(20, w / 5, h / 4)) + C(x + w - 24, y + 24, Math.min(8, w / 12), '#ffffff88') + T(cx, cy + a * .1, s.n, a, '#3b1f10', {a: 'middle', mw: w - 22}) + T(cx, cy + a * .1 + b + 8, money(s.v), b, d.up ? '#c1271b' : '#0f6b45', {a: 'middle', mw: w - 22}), {at: .2 + i * .13, dur: .6}); }).join('')
      + N(195, 788, d.total, 32, '#5a2d0c', {a: 'middle', pre: '整盒 ', mw: 340}) + T(195, 818, (more ? `另有 ${more} 檔${pick(d, '賠錢', '賺錢')}　` : '') + both(d), 14, '#5a2d0c', {a: 'middle', w: 700, mw: 350});
  },
});
