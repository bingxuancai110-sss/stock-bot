/* 明信片 */
export default ({T, R, C, L, P, G, BG, grad, abs, pct, pick, sun}) => ({
  name: '明信片', backdrop: '#453a30', use: ['line', 'podium'],
  theme: {bg: '#efe4d4', ink: '#3a3128', card: '#fffdf7', up: '#cf4b3a', down: '#4b8068', f: 'serif', radius: 6, edge: '#dccfba', edgeW: 1.5},
  say: () => ({steps: '一路上的風景', stocks: '同行的旅伴'}),
  hero(d) {
    const S = {f: 'serif'}, K = '#3a3128', RED = '#c1121f', tint = d.up ? ['#8fd0f0', '#fbe6b0'] : ['#ffb88c', '#de6262'], hill = d.up ? ['#5f9e6e', '#3f7a55'] : ['#6d3b47', '#4a2733'];
    const body = ['親愛的自己：', `${d.W}${pick(d, '多了', '少了')} ${abs(d.total)}。`, d.steps.length > 1 ? (d.up ? `${d.best.l}陽光最好，` : `${d.worst.l}風很大，`) : `${d.last.l}出門走走，`, d.up ? `${d.top.n}最爭氣。` : `${d.top.n}最調皮。`, d.up ? '好天氣會記得，' : '天氣總會好轉，', d.up ? `${d.NX}見。` : '勿念。'];
    return BG('#c9b8a6') + G('drop', `<g transform="rotate(-2 195 250)">${R(20, 60, 350, 380, '#fff', 6)}${grad('pc', ...tint)}${R(36, 76, 318, 300, 'url(#pc)')}${d.up ? sun(276, 156, 32) : C(270, 160, 44, '#ffe29a')}${P('M36 290L120 200L180 270L250 190L354 300V376H36Z', hill[0])}${P('M36 330Q130 290 220 340T354 330V376H36Z', hill[1])}${T(52, 118, pick(d, '來自高處的問候', '來自低點的問候'), 22, '#fff')}${T(195, 418, `${d.range}　台股`, 20, hill[1], {a: 'middle'})}</g>`, {at: 0, dur: .7, n: 420})
      + G('up', `<g transform="rotate(2 195 640)">${R(20, 470, 350, 330, '#fffdf7', 6)}${L(232, 494, 232, 774, '#d8cfc0')}${body.map((t, i) => G('left', T(38, 522 + i * 44, t, 19, K, {mw: 186, ...S}), {at: .7 + i * .22, n: 10}) + L(38, 534 + i * 44, 220, 534 + i * 44, '#e5dccd', 1)).join('')}${T(250, 634, '寄給', 13, '#8a7d6b', {w: 700})}${T(250, 666, `${d.NX}的你`, 19, K, {mw: 112, ...S})}${T(250, 742, '大盤寄來', 13, '#8a7d6b', {w: 700})}${T(250, 768, pct(d.mkt), 19, K)}</g>`, {at: .25, dur: .7, n: 380})
      + G('stamp', `<g transform="rotate(4 322 540)">${R(286, 496, 68, 80, '#fff', 2, `stroke="${RED}" stroke-width="3" stroke-dasharray="5 4"`)}${T(320, 532, 'BOT', 17, RED, {a: 'middle'})}${T(320, 560, pct(d.you), 15, RED, {a: 'middle', mw: 58})}</g>`, {at: 1.8, dur: .35, o: '320,536'});
  },
});
