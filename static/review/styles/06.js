/* 撲滿：錢的水位升了或降了 */
export default ({T, N, R, C, L, P, G, BG, abs, pct, both, pick}) => ({
  name: '撲滿', backdrop: '#5a2d1c', use: ['bars', 'bubbles'],
  theme: {bg: '#fde7d6', ink: '#5a2d1c', card: '#fff8f0', up: '#e5533c', down: '#2f8f6b', acc: '#ffb03a', radius: 24},
  say: d => ({stocks: d.up ? '誰存最多進來？' : '誰漏掉最多？'}),
  hero(d) {
    const K = '#5a2d1c', jar = 'M112 214H278V244Q340 272 340 354V694Q340 746 288 746H102Q50 746 50 694V354Q50 272 112 244Z', mid = 450, move = Math.max(34, Math.min(120, Math.abs(d.you ?? 7) * 11));
    const old = d.up ? mid + move / 2 : mid - move / 2 - 30, now = d.up ? old - move : old + move, c = d.up ? '#d52b2f' : '#0f7a4d', top = Math.min(old, now);
    return BG('#fde7d6') + T(28, 98, `${d.W}的撲滿`, 38, K) + T(28, 142, pick(d, '水位升了', '水位降了'), 38, K)
      + `<defs><clipPath id="jar"><path d="${jar}"/></clipPath></defs><g data-still>${P(jar, '#fff', `stroke="${K}" stroke-width="7"`)}${R(104, 186, 182, 32, K, 10)}</g>`
      + `<g clip-path="url(#jar)" data-still>${G('up', G('wave', P(`M0 ${now}${'q20 -14 40 0t40 0'.repeat(7)}V1200H0Z`, '#ffb03a'), {n: 30, o: '0,0'}), {at: .4, dur: 1.4, n: old - now})}${[[110, 694], [170, 718], [232, 696], [292, 714], [140, 654], [262, 644], [200, 666]].map(([x, y], i) => G('fall', C(x, y, 26, '#ffd166', 'stroke="#c77b12" stroke-width="4"') + T(x, y + 8, '$', 22, '#c77b12', {a: 'middle'}), {at: .2 + i * .08, dur: .55, n: 420})).join('')}</g>`
      + L(58, old, 332, old, K, 3, 'stroke-dasharray="8 7"') + T(195, old + (d.up ? 28 : -12), `${d.start} ${abs(d.from)}`, 17, K, {a: 'middle', mw: 240}) + G('fade', T(195, d.up ? now - 16 : now + 48, `現在 ${abs(d.to)}`, 24, K, {a: 'middle', mw: 250}), {at: 1.4})
      + G('fade', P(`M362 ${old}V${now}M354 ${now + (d.up ? 12 : -12)}L362 ${now}L370 ${now + (d.up ? 12 : -12)}`, 'none', `stroke="${c}" stroke-width="5"`), {at: 1.2})
      + N(195, 792, d.total, 36, c, {a: 'middle', abs: 1, pre: pick(d, '多存 ', '漏掉 '), mw: 340}) + T(195, 822, both(d), 15, K, {a: 'middle', w: 700});
  },
});
