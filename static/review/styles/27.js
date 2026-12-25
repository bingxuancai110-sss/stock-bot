/* 披薩：誰吃掉最大塊 */
export default ({T, N, C, P, G, BG, top, abs, both, pick, tone}) => ({
  name: '披薩', backdrop: '#4a1d0c', use: ['blocks', 'bars'],
  theme: {bg: '#fff0d9', ink: '#7a2e12', card: '#fffaf1', up: '#d62828', down: '#5a9367', acc: '#f4a261', radius: 20},
  say: () => ({steps: '每天切一塊', stocks: '料放最多的是？'}),
  hero(d) {
    const K = '#7a2e12', cx = 195, cy = 382, r = 160, items = top(d.side, 7), cols = ['#c1121f', '#f4a261', '#ffd166', '#e76f51', '#f6bd60', '#f28482', '#e9c46a']; let a = -Math.PI / 2, h = '';
    items.forEach((s, i) => {
      const part = Math.abs(s.v) / d.sideTotal, b = a + part * Math.PI * 2, p = (t, q) => `${(cx + Math.cos(t) * q).toFixed(1)} ${(cy + Math.sin(t) * q).toFixed(1)}`, m = (a + b) / 2, big = part > .2, far = r * (big ? .6 : .76), tx = cx + Math.cos(m) * far, ty = cy + Math.sin(m) * far, out = i ? 0 : 12;
      const shape = part > .998 ? C(cx, cy, r, cols[i]) : P(`M${cx} ${cy}L${p(a, r)}A${r} ${r} 0 ${b - a > Math.PI ? 1 : 0} 1 ${p(b, r)}Z`, cols[i], 'stroke="#fff0d9" stroke-width="5" stroke-linejoin="round"');
      const [x, y] = part > .998 ? [cx, cy] : [tx, ty], ink = i ? '#3b1406' : '#fff';
      h += G('pop', `<g transform="translate(${(Math.cos(m) * out).toFixed(1)} ${(Math.sin(m) * out).toFixed(1)})">${shape}${part > .055 ? T(x, y, s.n, big ? 23 : 13, ink, {a: 'middle', mw: big ? 110 : Math.min(60, part * 520)}) + T(x, y + (big ? 25 : 15), `${Math.round(part * 100)}%`, big ? 20 : 12, ink, {a: 'middle'}) : ''}</g>`, {at: .3 + i * .16, dur: .6, o: `${cx},${cy}`}); a = b;
    });
    const other = d.stocks.length - d.side.length;
    return BG('#fff0d9') + T(28, 98, `${d.W}的${pick(d, '賺錢', '虧損')}披薩`, 34, K, {mw: 334}) + T(28, 130, pick(d, '誰貢獻最大塊？', '誰吃掉最大塊？'), 20, K, {w: 700}) + `<g data-still>${C(cx, cy, r + 18, '#d99a4e')}${C(cx, cy, r, '#ffe3a3')}</g>` + h
      + N(195, 636, d.total, 60, tone(d.total), {a: 'middle', mw: 340}) + T(195, 678, `${d.top.n}一塊就 ${abs(d.top.v)}`, 19, K, {a: 'middle', mw: 330}) + (other ? T(195, 712, `另外 ${other} 檔${pick(d, '賠錢', '賺錢')}，已經算在總數裡`, 14, K, {a: 'middle', w: 700}) : '') + T(195, 760, both(d), 17, K, {a: 'middle', w: 700});
  },
});
