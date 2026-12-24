/* 健檢報告 */
export default ({T, R, C, L, P, G, BG, money, pct, pick, versus}) => ({
  name: '健檢報告', backdrop: '#11433d', use: ['bars', 'tree'],
  theme: {bg: '#e6f4f1', ink: '#17424a', card: '#ffffff', up: '#e5534b', down: '#2a9d8f', onDown: '#13776b', acc: '#2a9d8f', radius: 18},
  say: d => ({steps: '心跳紀錄', stocks: d.up ? '哪裡最健康？' : '哪裡在痛？'}),
  hero(d) {
    const K = '#17424a', v = d.path, hi = Math.max(...v), lo = Math.min(...v), n = v.length, Y = q => 212 + (hi - q) / (hi - lo || 1) * 84, w = 310 / (n - 1);
    let beat = `M40 ${Y(v[0])}`; for (let i = 1; i < n; i++) { const x = 40 + (i - 1) * w, a = Y(v[i - 1]), b = Y(v[i]); beat += `H${x + w * .3}L${x + w * .4} ${a - 12}L${x + w * .5} ${a}L${x + w * .75} ${b}H${x + w}`; }
    const all = d.ups + d.downs, tag = (v, a, b, words) => v >= a ? [words[0], '#e5383b'] : v >= b ? [words[1], '#f4a261'] : [words[2], '#2a9d8f'], main = d.up ? d.best : d.worst;
    const rows = [[`${d.B}損益`, money(d.total), d.total, d.up ? '良好' : '偏低'], ['報酬率', pct(d.you), d.you, d.you >= 0 ? '良好' : d.big ? '過低' : '偏低'], ['跟大盤差', d.lead == null ? '—' : pct(d.lead), d.lead, d.lead >= 0 ? '贏' : '落後'], ['賺錢檔數', `${d.ups}/${all}`, d.ups * 2 - all, d.ups * 2 >= all ? '正常' : '偏少'], [`${pick(d, '最旺', '最痛')}的${d.week ? '一天' : '一週'}`, main.l, d.total, '觀察']];
    const note = d.up ? (d.lead >= 0 ? '身體很好，繼續保持。' : '有賺，但體力輸給大盤一點。') : d.lead >= 0 ? '流感季，你比別人健康。' : d.big ? `${d.W}傷得不輕，先好好休息。` : '小感冒，多觀察幾天。';
    return BG('#e6f4f1') + `<g data-still>${R(18, 56, 354, 750, '#fff', 18)}${R(18, 56, 354, 92, '#2a9d8f', 18)}${R(18, 126, 354, 22, '#2a9d8f')}</g>` + G('pop', R(46, 80, 14, 44, '#fff', 3) + R(31, 95, 44, 14, '#fff', 3), {at: .1}) + T(94, 100, '持股健檢報告', 26, '#fff') + T(94, 126, d.range, 13, '#d9f2ee', {w: 700})
      + T(40, 184, '心電圖', 14, '#6c8a90', {w: 700}) + G('draw', P(beat, 'none', 'stroke="#e5383b" stroke-width="4" stroke-linejoin="round"'), {at: .3, dur: 1.8})
      + rows.map(([a, b, v, c], i) => { const y = 366 + i * 62, good = v == null || v >= 0; return L(40, y - 36, 350, y - 36, '#dfeeec') + T(40, y, a, 17, K, {w: 700}) + T(244, y + 1, b, 23, K, {a: 'end', mw: 116}) + G('pop', R(268, y - 22, 78, 30, c === '觀察' ? '#8fb7bd' : good ? '#e5383b' : '#2f8f6b', 15) + T(307, y - 1, c, 14, '#fff', {a: 'middle'}), {at: .9 + i * .15}); }).join('')
      + R(34, 684, 322, 86, '#fff4df', 14) + T(52, 716, '醫師建議', 13, '#a86b12', {w: 700}) + T(52, 746, note, 17, K, {w: 700, mw: 290}) + T(195, 794, '紅色是賺錢，綠色是賠錢', 12, '#6c8a90', {a: 'middle', w: 700});
  },
});
