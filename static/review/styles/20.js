/* 電梯樓層 */
export default ({T, N, R, L, P, G, BG, abs, short, both, pick, tone}) => ({
  name: '電梯', backdrop: '#2c2e33', use: ['line', 'bars'],
  theme: {bg: '#d9dce1', ink: '#2b2f36', card: '#ffffff', up: '#e5383b', down: '#0f9d63', acc: '#ffb02e', radius: 12},
  say: d => ({steps: '樓層紀錄', stocks: d.up ? '誰按了上樓？' : '誰按了下樓？'}),
  hero(d) {
    const n = d.steps.length + 1, gap = 8, h = Math.min(104, (548 - (n - 1) * gap) / n), LED = '#ffb02e', wave = d.steps.some(s => s.v > 0 !== d.up && s.v);
    const floors = [{l: d.start, v: null, to: d.from}, ...d.steps.map((s, i) => ({l: s.l, v: s.v, to: d.path[i + 1]}))];
    return BG('#6b6f76') + R(24, 62, 342, 116, '#1d1f24', 16) + G('blink', P(d.up ? 'M66 98L88 138H44Z' : 'M44 100H88L66 140Z', LED), {o: '0,0'}) + N(346, 142, d.total, 56, LED, {a: 'end', mw: 240}) + T(195, 210, `${d.B}電梯　${wave ? pick(d, '有停有上', '有停有下') : pick(d, '一路往上', '只往下')}`, 18, '#fff', {a: 'middle'})
      + floors.map((f, i) => { const y = 226 + i * (h + gap), open = i === n - 1; return G('up', R(24, y, 342, h, '#dfe1e5', 10) + R(34, y + 8, 88, h - 16, '#5a5f69', 6) + (open ? `<g>${G('left', R(34, y + 8, 14, h - 16, '#b9bec6', 4), {at: 1.6, dur: .7, n: -30})}${G('right', R(108, y + 8, 14, h - 16, '#b9bec6', 4), {at: 1.6, dur: .7, n: -30})}${T(78, y + h / 2 + 7, '到了', 18, LED, {a: 'middle'})}</g>` : R(34, y + 8, 88, h - 16, '#b9bec6', 6) + L(78, y + 8, 78, y + h - 8, '#8a9099', 3))
        + T(140, y + h * .4, f.l, Math.min(18, h * .22), '#2b2f36') + T(140, y + h * .78, abs(f.to), Math.min(29, h * .34), '#2b2f36', {mw: 122}) + (f.v == null ? T(311, y + h / 2 + 5, '起點', 16, '#6b6f76', {a: 'middle'}) : R(270, y + h / 2 - 19, 86, 38, f.v > 0 ? '#e5383b' : '#0f9d63', 19) + T(313, y + h / 2 + 6, (f.v > 0 ? '▲' : '▼') + short(Math.abs(f.v)).replace('+', ''), 16, '#fff', {a: 'middle', mw: 76})), {at: .2 + i * .16, n: 30}); }).join('')
      + T(195, 808, both(d), 16, '#fff', {a: 'middle', w: 700});
  },
});
