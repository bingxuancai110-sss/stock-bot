/* 花園：賺錢的開花，賠錢的垂頭 */
export default ({T, N, R, C, P, G, BG, grad, top, short, both, pick, tone, sun, cloud}) => ({
  name: '花園', backdrop: '#1f4030', use: ['bars', 'bubbles'],
  theme: {bg: '#eaf6e0', ink: '#24503a', card: '#ffffff', up: '#e8615a', down: '#5d9a6b', acc: '#e9a23b', radius: 24},
  say: d => ({steps: '長高還是縮水？', stocks: d.up ? '開最大的花' : '最需要澆水的'}),
  hero(d) {
    const K = '#24503a', list = top(d.stocks, 10), most = Math.max(...list.map(s => Math.abs(s.v)), 1), one = list.length <= 5, cols = one ? list.length || 1 : 5;
    const bed = (row, base) => list.slice(row * 5, row * 5 + 5).map((s, i) => {
      const w = 350 / cols, x = 20 + w * (i + .5) + (one ? 0 : (cols - list.slice(row * 5, row * 5 + 5).length) * w / 2), up = s.v > 0, k = Math.abs(s.v) / most, tall = up ? 96 + k * 54 : 118, droop = 26 + k * 44, fx = up ? x : x + 24, fy = up ? base - tall : base - tall + droop, r = up ? 11 + k * 7 : 9, c = ['#e76f51', '#f4a261', '#e9c46a', '#d46a9a', '#9d7ad2'][i % 5];
      const stem = up ? `M${x} ${base}Q${x - 8} ${base - tall / 2} ${fx} ${fy}` : `M${x} ${base}Q${x - 10} ${base - tall - 26} ${fx} ${fy}`;
      return G('growY', P(stem, 'none', 'stroke="#4f8a47" stroke-width="6" stroke-linecap="round"') + P(`M${x - 1} ${base - 40}q-22 -6 -24 -24q20 2 24 24`, '#6aa85a'), {at: .15 + (row * 5 + i) * .07, dur: .7, o: `${x},${base}`})
        + G('pop', G('sway', [0, 72, 144, 216, 288].map(a => C(fx + Math.cos(a * Math.PI / 180) * r, fy + Math.sin(a * Math.PI / 180) * r, r * .92, up ? c : '#b9a58c', 'opacity=".95"')).join('') + C(fx, fy, r * .7, up ? '#ffe08a' : '#7a5a3a'), {n: up ? 9 : 3, o: `${fx},${fy + 12}`}), {at: .6 + (row * 5 + i) * .07, o: `${fx},${fy}`})
        + T(x, base + 26, s.n, 13, row || one ? '#fff' : K, {a: 'middle', mw: w - 6}) + T(x, base + 45, short(s.v), 13, row || one ? (up ? '#ffd0c4' : '#c9f0d2') : tone(s.v), {a: 'middle', mw: w - 6});
    }).join('');
    return grad('gd', ...(d.up ? ['#aee0ff', '#f7fce6'] : ['#c3ccd6', '#eef1ea'])) + BG('url(#gd)') + (d.up ? sun(322, 116, 26) : cloud(316, 110, .8, '#93a1b0')) + T(28, 94, '你的花園', 36, K) + T(28, 128, d.downs && d.ups ? `${d.ups} 朵盛開，${d.downs} 朵垂頭` : d.ups ? `${d.ups} 朵全部盛開` : `${d.downs} 朵全垂頭`, 23, K) + N(195, 206, d.total, 52, tone(d.total), {a: 'middle', mw: 320}) + T(195, 236, both(d), 15, K, {a: 'middle', w: 700})
      + `<g data-still>${R(0, 712, 390, 132, '#8a5a3b')}${R(0, 700, 390, 22, '#7fb069')}${one ? '' : R(10, 444, 370, 8, '#7fb069', 4)}</g>` + (one ? bed(0, 706) : bed(0, 446) + bed(1, 706));
  },
});
