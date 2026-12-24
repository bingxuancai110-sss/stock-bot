/* 餐廳菜單 */
export default ({T, N, R, L, G, BG, money, pick, top, both, tone}) => ({
  name: '餐廳菜單', backdrop: '#2e140d', use: ['blocks', 'bubbles'],
  theme: {bg: '#f8ecd4', ink: '#4a2314', card: '#fffaf0', up: '#b8321f', down: '#3f7d5a', edge: '#8a5a2b', edgeW: 2, f: 'serif', radius: 12},
  say: d => ({steps: d.week ? '每日特餐' : '每週特餐', stocks: d.up ? '最好吃的是？' : '最難吃的是？'}),
  hero(d) {
    const K = '#4a2314', S = {f: 'serif'}, cook = d.up ? ['黃金', '香煎', '蜜汁', '酥炸', '招牌', '清爽'] : ['紅燒', '清蒸', '麻辣', '涼拌', '小炒', '苦味'], dishes = top(d.stocks, 7), n = d.steps.length;
    let at = .3, h = BG('#5b2a1e') + `<g data-still>${R(22, 52, 346, 746, '#f8ecd4', 8)}${R(34, 64, 322, 722, 'none', 6, 'stroke="#8a5a2b" stroke-width="2"')}</g>` + T(195, 122, pick(d, '賺錢小館', '虧損小館'), 44, K, {a: 'middle', ...S}) + T(195, 150, `${d.B}套餐　${d.range}`, 13, '#8a5a2b', {a: 'middle', w: 700});
    const total = dishes.length + n, gap = Math.min(36, 392 / total), sec = (y, t) => { h += T(195, y, `— ${t} —`, 19, '#a3361f', {a: 'middle', ...S}); };
    const dish = (y, name, v) => { h += G('left', T(52, y, name, 19, K, {mw: 150, ...S}) + L(210, y - 5, 254, y - 5, '#8a5a2b', 2, 'stroke-dasharray="2 5"') + T(338, y, money(v), 18, v > 0 ? '#b8321f' : K, {a: 'end', mw: 80}), {at, dur: .3, n: 16}); at += .07; };
    let y = 190; sec(y, '主廚招牌'); y += 6;
    dishes.forEach((s, i) => { y += gap; dish(y, (s.rest ? '' : cook[i % 6]) + s.n, s.v); });
    y += gap + 14; sec(y, d.week ? '每日特餐' : '每週特餐'); y += 6;
    d.steps.forEach(s => { y += gap; dish(y, `${s.l}　${s.dt}`, s.v); });
    return h + L(52, 712, 338, 712, K, 3) + T(52, 754, '合計', 26, K, S) + N(338, 756, d.total, 38, tone(d.total), {a: 'end', mw: 200}) + T(195, 820, both(d), 15, '#f8ecd4', {a: 'middle', w: 700});
  },
});
