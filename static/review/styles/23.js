/* 潛水和起飛：賠錢往海裡潛，賺錢往天上飛 */
export default ({T, N, R, C, L, P, G, BG, grad, cloud, pct, pabs, money, pick}) => ({
  name: '上天下海', backdrop: '#04233a', use: ['line', 'tree'],
  theme: d => d.up ? {bg: '#dff2ff', ink: '#123a63', card: '#ffffff', up: '#f0584a', down: '#2c8c7c', acc: '#f0584a', radius: 22} : {bg: '#0c3f5f', ink: '#e8f7ff', card: '#12527a', up: '#ff7b6b', down: '#1fa187', acc: '#ffd166', radius: 22, soft: '#8fc3dc'},
  say: d => ({steps: d.up ? '飛行高度' : '潛水紀錄', stocks: d.up ? '誰是推進器？' : '誰是鉛塊？'}),
  hero(d) {
    const far = Math.max(Math.abs(d.you || 0), Math.abs(d.mkt || 0), .5), top = [1, 2, 4, 6, 10, 20, 40, 100].find(q => q >= far * 1.02) || Math.ceil(far), up = d.up, zero = up ? 730 : 262, Y = v => zero - v / top * 450, clampY = y => Math.max(250, Math.min(730, y));
    const K = up ? '#123a63' : '#fff', fish = (x, y, s, c, i) => G('swim', `<g transform="translate(${x} ${y}) scale(${s})">${P('M-30 0Q0 -24 28 0Q0 24 -30 0ZM26 0L46 -16V16Z', c)}${C(-14, -4, 4, '#06324f')}</g>`, {n: i, o: '0,0'});
    const you = clampY(Y(d.you || 0)), mkt = clampY(Y(d.mkt || 0)), rider = (x, y, c, name, v, at) => G('up', G('bob', (up ? P(`M${x} ${y - 46}Q${x + 24} ${y - 16} ${x + 17} ${y + 22}H${x - 17}Q${x - 24} ${y - 16} ${x} ${y - 46}Z`, c) + C(x, y - 10, 9, '#dff6ff') + P(`M${x - 17} ${y + 6}L${x - 32} ${y + 30}L${x - 15} ${y + 22}ZM${x + 17} ${y + 6}L${x + 32} ${y + 30}L${x + 15} ${y + 22}Z`, '#33506e') + G('blink', P(`M${x - 11} ${y + 24}L${x} ${y + 54}L${x + 11} ${y + 24}Z`, '#ffb02e'), {n: x, o: '0,0'})
      : C(x, y - 22, 20, c) + C(x + 6, y - 25, 9, '#dff6ff') + R(x - 16, y - 6, 32, 40, c, 13) + L(x - 9, y + 30, x - 22, y + 56, c, 9, 'stroke-linecap="round"') + L(x + 8, y + 30, x + 18, y + 58, c, 9, 'stroke-linecap="round"') + [0, 1, 2].map(i => G('bubble', C(x + 26 + i * 6, y - 34, 4 + i * 2, 'none', 'stroke="#fff" stroke-width="2"'), {n: i, o: '0,0'})).join(''))
      + R(x + 34, y - 14, 122, 42, '#fff', 14) + T(x + 95, y + 14, `${name} ${pct(v)}`, 18, '#08304a', {a: 'middle', mw: 110}), {n: 6, o: '0,0'}), {at, dur: 1.8, n: zero - y});
    return grad('dv', ...(up ? ['#3f9df0', '#bfe4ff', '#fff2d6'] : ['#9fdcf5', '#1d7fb0', '#06324f'])) + BG('url(#dv)') + T(28, 94, d.W + pick(d, '起飛了', '下潛了'), 34, up ? '#fff' : '#08304a') + T(28, 162, pabs(d.you), 70, up ? '#fff' : '#08304a', {ls: -2, mw: 300})
      + (up ? cloud(320, 200, .6, '#ffffffcc') + G('bob', cloud(90, 420, .6, '#ffffffaa'), {n: 5, o: '0,0'}) + G('bob', cloud(330, 560, .7, '#ffffff99'), {n: -5, o: '0,0'}) : fish(310, 320, .9, '#ffd166', 1) + fish(110, 736, .7, '#ff8c69', 2) + fish(330, 640, .6, '#c7f464', 4))
      + [0, .25, .5, .75, 1].map(q => { const y = zero + (up ? -1 : 1) * q * 450; return L(20, y, 46, y, K, 3) + T(54, y + 5, q ? (up ? '+' : '−') + +(q * top).toFixed(2) + '%' : up ? '地面' : '水面', 13, K, {w: 700}); }).join('')
      + (d.mkt == null ? '' : rider(128, mkt, '#f4a261', '大盤', d.mkt, .4)) + rider(214, Math.abs(you - mkt) < 60 ? clampY(you + (you <= mkt ? -34 : 34)) : you, '#e63946', '你', d.you, .7)
      + (up ? `<g data-still>${R(0, 770, 390, 80, '#6db35c')}</g>` : '') + T(195, 814, `${d.B} ${money(d.total)}　${pick(d, '燃料還很夠', `氣瓶還夠，${d.NX}上浮`)}`, 17, '#fff', {a: 'middle', mw: 350});
  },
});
