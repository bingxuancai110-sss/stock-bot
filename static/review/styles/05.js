/* 便利商店收據：一行一行印出來 */
export default ({T, N, R, G, L, P, BG, money, pct, top, pick, tone}) => {
  const K = '#222', paper = (h = 800) => { let z = 'M26 58'; for (let x = 26; x < 364; x += 13) z += `L${x + 6.5} 50L${x + 13} 58`; z += `V${h}`; for (let x = 364; x > 26; x -= 13) z += `L${x - 6.5} ${h + 8}L${x - 13} ${h}`; return `<g data-still>${P(z + 'Z', '#fffef9')}</g>`; };
  const dash = y => L(46, y, 344, y, K, 2, 'stroke-dasharray="6 5"');
  return {
    name: '便利商店收據', backdrop: '#262f3b', use: ['rows', 'bars'],
    theme: {bg: '#fffef9', ink: K, card: '#f4f1e8', radius: 8, up: '#e5383b', down: '#0f8a5e'},
    say: d => ({steps: '每天的明細', stocks: d.up ? '回饋最多的是？' : '花最多的是？'}),
    hero(d) {
      const items = top(d.stocks, 10), gap = Math.min(40, 360 / Math.max(items.length, 1));
      let h = BG('#3d4a5c') + paper() + T(195, 106, '台股 BOT 便利商店', 24, K, {a: 'middle'}) + T(195, 130, `${d.B}${pick(d, '點數回饋', '消費')}明細　${d.range}`, 13, '#777', {a: 'middle', w: 700}) + dash(148);
      items.forEach((s, i) => { const y = 182 + i * gap; h += G('left', T(46, y, s.n, 18, K, {w: 700, mw: 150}) + T(344, y, money(s.v), 18, s.v > 0 ? '#d52b2f' : K, {a: 'end', w: 700, mw: 140}), {at: .3 + i * .1, dur: .3, n: 14}); });
      h += dash(552) + T(46, 602, '合計', 30, K) + N(344, 604, d.total, 48, tone(d.total), {a: 'end', ls: -2, mw: 220}) + T(46, 636, '大盤同期', 15, '#777', {w: 700}) + T(344, 636, pct(d.mkt), 15, '#777', {a: 'end', w: 700}) + T(46, 658, '你的同期', 15, '#777', {w: 700}) + T(344, 658, pct(d.you), 15, '#777', {a: 'end', w: 700}) + dash(674);
      let code = ''; for (let i = 0, x = 70; x < 320; i++) { const w = [2, 4, 2, 6, 3][i % 5]; code += R(x, 696, w, 52, K); x += w + [3, 2, 4, 2, 3, 2, 5][i % 7]; }
      return h + G('growX', code, {at: 1.3, dur: .5, o: '195,700'}) + T(195, 780, pick(d, `賺到了！${d.NX}再來`, `謝謝光臨，${d.NX}再來`), 15, K, {a: 'middle', w: 700});
    },
  };
};
