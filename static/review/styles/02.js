/* 天氣：你和大盤是兩顆氣球，飛多高就是漲跌多少。 */
export default ({T, N, R, C, L, P, G, BG, grad, cloud, drops, sun, bolt, pct, versus, tone, pick}) => ({
  name: '天氣', backdrop: '#2b3f5c', use: ['rows', 'bubbles'],
  theme: {bg: '#e3f0fb', ink: '#1d3557', card: '#ffffff', up: '#ff6b57', down: '#3f8f77', acc: '#ff6b57', radius: 26},
  say: d => ({steps: `${d.W}的天氣紀錄`}),
  hero(d) {
    const word = d.up ? (d.big ? '大晴天' : '晴天') : (d.big ? '大雨' : '小雨'), sky = d.up ? ['#4aa8ee', '#d8f0ff'] : ['#5b7aa6', '#b9cfe4'];
    const most = Math.max(4, Math.abs(d.you || 0), Math.abs(d.mkt || 0)), Y = v => 480 - (v || 0) / most * 118, r = 48;
    const balloon = (x, v, c, c2, name) => { const y = Y(v); return G('up', G('bob', `<path d="M${x - 24} ${y + 40}L${x - 10} ${y + 74}M${x + 24} ${y + 40}L${x + 10} ${y + 74}" stroke="#4a3b2a" stroke-width="2"/><ellipse cx="${x}" cy="${y}" rx="${r}" ry="${r * 1.1}" fill="${c}"/><ellipse cx="${x}" cy="${y}" rx="${r * .45}" ry="${r * 1.1}" fill="${c2}"/>`
      + R(x - 13, y + 74, 26, 18, '#8a6441', 4) + R(x - 38, y - 17, 76, 34, '#fff', 17) + T(x, y + 6, name, 17, '#1d3557', {a: 'middle'}) + R(x - 42, y + 98, 84, 28, '#fff', 14) + T(x, y + 118, pct(v), 17, tone(v), {a: 'middle', mw: 76}), {n: 5, o: '0,0'}), {at: .3, dur: 1.5, n: d.up ? 230 : -200}); };
    return grad('sky', ...sky) + BG('url(#sky)') + T(28, 96, `${d.B}天氣　${d.range}`, 17, '#fff', {w: 700}) + T(26, 156, word, 56, '#fff') + N(28, 214, d.total, 46, '#fff', {ls: -1, mw: 200})
      + (d.up ? sun(302, 156, 42) + G('bob', cloud(330, 232, .7, '#ffffffdd'), {n: 4, o: '0,0'}) : cloud(292, 140, 1.25, '#44597a') + drops(292, 196, 10) + (d.big ? bolt(286, 188, 1.1) : ''))
      + L(24, 480, 366, 480, '#fff', 2, 'stroke-dasharray="6 7" opacity=".85"') + T(28, 472, `${d.start}的高度`, 13, '#fff', {w: 700})
      + (d.mkt == null ? '' : balloon(290, d.mkt, '#8ea6c4', '#c3d3e6', '大盤')) + balloon(d.mkt == null ? 195 : 142, d.you, '#ff6b57', '#ffc2b8', '你')
      + `<g data-still>${P('M0 752Q90 706 190 742T390 724V844H0Z', d.up ? '#86c46b' : '#6aa681') + P('M0 790Q110 756 220 786T390 776V844H0Z', d.up ? '#5da653' : '#4f8a68')}</g>` + T(195, 822, versus(d), 18, '#fff', {a: 'middle'});
  },
});
