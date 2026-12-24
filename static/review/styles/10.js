/* 手帳貼紙 */
export default ({width, T, N, R, G, BG, money, short, both, pick, tone}) => {
  const K = '#33312c', page = () => BG('#f7f4ec') + `<g data-still>${Array.from({length: 15}, (_, i) => R(i * 26, 0, 1, 844, '#dcd7c8')).join('')}${Array.from({length: 33}, (_, i) => R(0, i * 26, 390, 1, '#dcd7c8')).join('')}</g>`;
  const note = (x, y, w, h, c, r, body, at) => G('pop', `<g transform="rotate(${r} ${x + w / 2} ${y + h / 2})">${R(x + 4, y + 6, w, h, '#00000018')}${R(x, y, w, h, c)}${R(x + w / 2 - 36, y - 12, 72, 24, '#ffffffaa')}${body}</g>`, {at, dur: .6});
  return {
    name: '手帳貼紙', backdrop: '#4a463c', use: ['line', 'tree'],
    theme: {ink: K, card: '#fffdf6', up: '#f07167', down: '#3a9d75', radius: 4, paint: page},
    say: d => ({steps: `${d.W}的心情曲線`, stocks: d.up ? '貼最大的獎勵貼紙' : '要檢討的在這'}),
    hero(d) {
      const n = d.steps.length, rows = Math.ceil(n / 2), hh = Math.min(108, (266 - (rows - 1) * 20) / rows);
      let h = page() + G('growX', R(28, 98, Math.min(300, width(`${d.W}的我　${d.range}`, 25)), 20, '#ffe566'), {at: .2, o: '28,98'}) + T(28, 114, `${d.W}的我　${d.range}`, 25, K, {mw: 300})
        + note(30, 152, 330, 184, '#fff', -2, T(52, 198, pick(d, '賺到的好心情（和錢）', '花掉的心情（和錢）'), 17, K, {w: 700}) + N(195, 280, d.total, 70, tone(d.total), {a: 'middle', ls: -3, mw: 300}) + T(195, 316, both(d), 15, K, {a: 'middle', w: 700}), .15);
      d.steps.forEach((s, i) => {
        const x = i % 2 ? 206 : 34, y = 372 + Math.floor(i / 2) * (hh + 20), face = s.v > 0 ? (s === d.best ? ':D' : ':)') : s === d.worst ? 'T_T' : ':(';
        h += note(x, y, 150, hh, s.v > 0 ? ['#ffd6d6', '#ffe1c2'][i % 2] : ['#cdeedb', '#b9e4cc'][i % 2], [3, -3, 2, -2, 2, -2][i], T(x + 14, y + hh * .36, `${s.s}  ${face}`, Math.min(18, hh * .24), K, {mw: 126}) + T(x + 75, y + hh * .78, short(s.v), Math.min(28, hh * .36), tone(s.v), {a: 'middle', mw: 132}), .4 + i * .14);
      });
      return h + note(34, 670, 322, 122, '#fff6a8', 1.5, T(56, 710, '記一筆', 15, K, {w: 700}) + T(56, 742, `${pick(d, '賺最多', '拖最多')}：${d.top.n} ${money(d.top.v)}`, 20, K, {mw: 286}) + T(56, 772, d.downs && d.ups ? `${d.ups} 檔賺、${d.downs} 檔賠` : d.ups ? '每一檔都是紅的！' : `${d.downs} 檔沒有一檔是紅的`, 16, K, {w: 700}), 1.1);
    },
  };
};
