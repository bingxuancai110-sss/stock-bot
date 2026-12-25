/* 登機證 */
export default ({T, N, R, C, L, P, G, BG, lines, money, short, pct, pick, tone}) => ({
  name: '登機證', backdrop: '#152d66', use: ['line', 'bars'],
  theme: {bg: '#dfe8fb', ink: '#14213d', card: '#ffffff', up: '#e5383b', down: '#13896a', acc: '#2b59c3', radius: 20},
  say: d => ({steps: '飛行紀錄', stocks: '行李清單'}),
  hero(d) {
    const K = '#14213d', BLUE = '#2b59c3', big = v => v >= 1e4 ? short(v).replace('+', '') : short(v).replace('+', ''), v = d.path, hi = Math.max(...v), lo = Math.min(...v), n = v.length, pts = v.map((q, i) => [54 + i * 282 / (n - 1), 304 + (hi - q) / (hi - lo || 1) * 104]);
    const road = pts.reduce((s, p, i) => i ? s + `C${(pts[i - 1][0] + p[0]) / 2} ${pts[i - 1][1]} ${(pts[i - 1][0] + p[0]) / 2} ${p[1]} ${p[0]} ${p[1]}` : `M${p[0]} ${p[1]}`, ''), bump = d.up ? d.best : d.worst;
    const cells = [['航班', `BOT${d.no}`], ['艙等', d.up ? '商務艙' : '經濟艙'], [pick(d, '爬升', '降落'), money(d.total), d.total], ['大盤', pct(d.mkt), d.mkt], ['你', pct(d.you), d.you], ['乘客', `${d.stocks.length} 檔`]];
    let code = ''; for (let i = 0, x = 62; x < 326; i++) { const w = [2, 5, 2, 3, 6][i % 5]; code += R(x, 668, w, 60, K); x += w + 3; }
    return BG(BLUE) + `<g data-still>${R(24, 64, 342, 706, '#fff', 24)}${R(24, 64, 342, 86, '#ffd23f', 24)}${R(24, 124, 342, 26, '#ffd23f')}</g>` + T(46, 118, '✈ 台股航空　登機證', 24, K)
      + T(46, 192, `出發　${d.start}`, 14, '#8791a5', {w: 700}) + T(46, 246, big(d.from), 46, K, {mw: 120}) + T(344, 192, `抵達　${d.last.l}`, 14, '#8791a5', {a: 'end', w: 700}) + T(344, 246, big(d.to), 46, K, {a: 'end', mw: 120}) + G('left', T(195, 240, '→', 30, BLUE, {a: 'middle'}), {at: .5, n: 30})
      + G('fade', `<path id="air" d="${road}" fill="none" stroke="${BLUE}" stroke-width="4" stroke-dasharray="3 9" stroke-linecap="round"/>`, {at: .2}) + G('along', P('M16 0L-10 -5L-4 -16H-9L-19 -4L-26 -7L-23 0L-26 7L-19 4L-9 16H-4L-10 5Z', K), {path: 'air', o: 'turn', at: .5, dur: 2.6, n: 1})
      + T(195, 448, `${pick(d, '順風', '亂流')}：${bump.l} ${money(bump.v)}`, 16, tone(bump.v), {a: 'middle', mw: 300})
      + cells.map(([a, b, v], i) => { const x = 46 + i % 3 * 106, y = 494 + Math.floor(i / 3) * 70; return T(x, y, a, 12, '#8791a5', {w: 700}) + T(x, y + 28, b, 19, v == null ? K : tone(v), {mw: 96}); }).join('')
      + L(24, 640, 366, 640, '#c5cbda', 2, 'stroke-dasharray="8 8"') + `<g data-still>${C(24, 640, 14, BLUE)}${C(366, 640, 14, BLUE)}</g>` + G('growX', code, {at: 1, dur: .5}) + T(195, 754, pick(d, `旅途愉快，${d.NX}續飛`, `感謝搭乘，${d.NX}起飛`), 13, '#8791a5', {a: 'middle', w: 700}) + T(195, 808, d.range, 16, '#fff', {a: 'middle', w: 700});
  },
});
