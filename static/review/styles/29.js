/* 魚缸：越大條金額越多，賺錢的會笑 */
export default ({T, N, R, C, P, G, BG, top, short, both, tone, pick}) => ({
  name: '魚缸', backdrop: '#3a2a1a', use: ['line', 'bubbles'],
  theme: {bg: '#d9f0fa', ink: '#1d3c52', card: '#ffffff', up: '#ff6b6b', down: '#3aa17e', acc: '#ff9f1c', radius: 28},
  say: d => ({steps: '水位變化', stocks: '泡泡越大，影響越大'}),
  hero(d) {
    const K = '#3a2a1a', list = top(d.stocks, 8), most = Math.max(...list.map(s => Math.abs(s.v)), 1), cols = ['#ff9f1c', '#ff6b6b', '#ffd166', '#c3f0a0', '#f7a8d8', '#c9b6ff', '#ffffff', '#ffc9a3'], spots = [[172, 320], [264, 452], [94, 462], [128, 560], [284, 566], [206, 640], [80, 644], [324, 650]];
    const level = Math.max(176, Math.min(230, 206 - (d.you || 0) * 3));
    const fish = (s, i) => {
      const [x, y] = spots[i], r = Math.max(30, Math.min([102, 62, 52, 48, 46, 42, 34, 34][i], 102 * Math.sqrt(Math.abs(s.v) / most))), dir = i % 2 ? -1 : 1, happy = s.v > 0, big = r > 58;
      return G('swim', G(dir > 0 ? 'right' : 'left', `<g transform="translate(${x} ${y}) scale(${dir} 1)">${P(`M${-r} 0Q0 ${-r * .85} ${r} 0Q0 ${r * .85} ${-r} 0ZM${r * .92} 0L${r * 1.42} ${-r * .5}V${r * .5}Z`, cols[i])}${C(-r * .58, -r * .12, r * .07 + 2, '#20130a')}${P(`M${-r * .82} ${r * .16}q${r * .13} ${(happy ? .12 : -.1) * r} ${r * .25} 0`, 'none', 'stroke="#20130a" stroke-width="2.5" stroke-linecap="round"')}</g>`
        + T(x + dir * r * .12, y + (big ? 2 : 5), s.n, big ? 24 : Math.max(11, r * .3), '#20130a', {a: 'middle', mw: r * 1.02}) + (big ? T(x + dir * r * .12, y + 27, short(s.v), 20, happy ? '#b3161b' : '#0b4a32', {a: 'middle', mw: r * .95}) : T(x, y + r * .62 + 13, short(s.v), 13, happy ? '#b3161b' : '#0b4a32', {a: 'middle'})), {at: .15 + i * .12, dur: .9, n: 300}), {n: i, o: '0,0'});
    };
    return BG('#fbe8d3') + T(28, 96, '你的魚缸', 36, K) + T(28, 128, pick(d, `大魚＝影響最大，${d.ups} 條在笑`, `大魚＝影響最大，${d.downs} 條不開心`), 17, K, {w: 700, mw: 334})
      + `<defs><clipPath id="tank"><rect x="20" y="160" width="350" height="566" rx="42"/></clipPath></defs><g data-still>${R(16, 156, 358, 574, '#e6f7fd', 46, `stroke="${K}" stroke-width="7"`)}</g><g clip-path="url(#tank)" data-still>${G('wave', P(`M0 ${level}${'q20 -9 40 0t40 0'.repeat(7)}V760H0Z`, '#8fd0ee'), {n: 18, o: '0,0'})}${P('M0 690Q90 672 200 688T400 680V760H0Z', '#e8c48a')}${[[52, 690], [338, 684]].map(([x, y]) => G('sway', P(`M${x} ${y}q-14 -36 2 -64M${x + 12} ${y}q12 -28 0 -50`, 'none', 'stroke="#4f9d69" stroke-width="7" stroke-linecap="round"'), {o: `${x},${y}`, n: 5})).join('')}${[70, 300, 210].map((x, i) => G('bubble', C(x, 520 + i * 50, 5 + i, 'none', 'stroke="#fff" stroke-width="2"'), {n: i * 2, o: '0,0'})).join('')}</g>`
      + list.map(fish).join('') + N(195, 784, d.total, 36, tone(d.total), {a: 'middle', pre: pick(d, '水位上升 ', '水位下降 '), abs: 1, mw: 340}) + T(195, 814, both(d), 15, K, {a: 'middle', w: 700});
  },
});
