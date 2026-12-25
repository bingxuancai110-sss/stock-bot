/* 大海報：一塊積木就是一筆錢，賺的從下面長出來，賠的掉下去。 */
export default ({T, N, R, G, BG, C, P, pick, abs, pct, both}) => ({
  name: '大海報', backdrop: '#0a3a29', use: ['blocks', 'tree'],
  theme: d => d.up ? {bg: '#fff4e2', ink: '#3a1210', card: '#ffffff', up: '#e4402f', down: '#0e7a55', radius: 22} : {bg: '#fff4e2', ink: '#10231c', card: '#ffffff', up: '#ff5a47', down: '#0e7a55', radius: 22},
  hero(d) {
    const main = d.up ? '#d93a2b' : '#0e7a55', cream = '#fff4e2', lime = d.up ? '#ffd84d' : '#c9f25c', cols = 12, sz = 25, gap = 4;
    const before = Math.max(d.from, 1), steps = [10, 100, 1e3, 1e4, 1e5, 1e6, 1e7].flatMap(u => [1, 1.5, 2, 3, 4, 5, 6, 8].map(k => k * u)), unit = steps.find(u => Math.max(before, d.to) / u <= 150) || 1e8;
    const moved = Math.max(1, Math.min(60, Math.round(Math.abs(d.total) / unit))), all = Math.max(moved, Math.min(156, Math.round((d.up ? d.to : before) / unit))), stay = all - moved;
    let h = BG(main) + T(28, 108, d.W, 44, cream) + T(28, 160, pick(d, '多了', '少了'), 44, cream) + N(20, 256, d.total, 104, lime, {abs: 1, ls: -5, mw: 350});
    for (let i = 0; i < all; i++) {
      const x = 22 + i % cols * (sz + gap), y = 288 + Math.floor(i / cols) * (sz + gap);
      if (i < stay) h += `<g data-still>${R(x, y, sz, sz, cream, 6)}</g>`;
      else if (d.up) h += G('drop', R(x, y, sz, sz, lime, 6), {at: .8 + (i - stay) * .05, dur: .5, n: 300});
      else h += `<g data-still>${R(x, y, sz, sz, 'none', 6, `stroke="${cream}" stroke-opacity=".45" stroke-width="1.5" stroke-dasharray="3 3"`)}</g>`;
    }
    if (!d.up) for (let i = 0; i < Math.min(moved, 24); i++) {
      const x = 26 + i * 137 % 330, y = 696 + i * 53 % 84, a = i * 47 % 70 - 35;
      h += G('fall', `<g transform="rotate(${a} ${x + 12} ${y + 12})">${R(x, y, sz, sz, lime, 6)}</g>`, {at: .8 + i * .06, dur: .7});
    }
    return h + T(195, 822, `一塊＝${abs(unit)} 元　${both(d)}`, 15, cream, {a: 'middle', w: 700, mw: 350});
  },
});
