/* 聊天對話 */
export default ({T, R, C, G, BG, width, money, pabs, pct, pick}) => ({
  name: '聊天對話', backdrop: '#1d3245', use: ['rows', 'podium'],
  theme: {bg: '#cfe0ee', ink: '#1c2a36', card: '#ffffff', up: '#ef5350', down: '#2e9e6b', acc: '#9be37c', radius: 24},
  say: d => ({steps: d.week ? '每天聊一句' : '每週聊一句', stocks: d.up ? '要謝謝誰？' : '要怪誰？'}),
  hero(d) {
    let y = 128, at = .2, h = BG('#cfe0ee') + `<g data-still>${R(0, 0, 390, 110, '#35546f')}</g>` + C(50, 72, 22, '#ffd23f') + T(50, 80, 'B', 22, '#35546f', {a: 'middle'}) + T(84, 70, '台股 BOT', 20, '#fff') + T(84, 92, '剛剛上線', 12, '#cfe0ee', {w: 700});
    const say = (me, lines, c = '#1c2a36', size = 18) => {
      const hh = lines.length * (size + 9) + 18, w = Math.min(330, Math.max(...lines.map(s => width(s, size))) + 34), x = me ? 374 - w : 16;
      h += G('pop', R(x, y, w, hh, me ? '#9be37c' : '#fff', 20) + lines.map((s, i) => T(x + 17, y + size + 9 + i * (size + 9), s, size, c, {w: 700, mw: 296})).join(''), {at, dur: .45, o: `${me ? 374 : 16},${y + hh}`});
      y += hh + 10; at += .38;
    };
    const RED = '#d02a2f', GRN = '#0f7a4d', c = d.up ? RED : GRN, names = d.side.slice(0, 3).map(s => `${s.n} ${money(s.v)}`), day = d.up ? d.best : d.worst, turn = d.up ? d.worst : d.best;
    say(1, [`${d.W}怎麼樣？`]); say(0, [pick(d, d.big ? '超好的！' : '還不錯～', d.big ? '不太好…' : '小跌一點')]); say(0, [money(d.total)], c, 40);
    say(1, [pick(d, '哇！大盤呢？', '蛤！大盤呢？')]); say(0, d.mkt == null ? ['大盤還沒有資料'] : [`大盤${d.mkt >= 0 ? '漲' : '跌'} ${pabs(d.mkt)}`, `你${d.you >= 0 ? '漲' : '跌'} ${pabs(d.you)}`]);
    if (names.length) { say(1, [pick(d, '誰的功勞 🎉', '誰害的 😭')]); say(0, names); }
    if (d.steps.length > 1) { say(1, [d.week ? '哪天？' : '哪一週？']); say(0, [`${day.l}，${d.D} ${money(day.v)}`]); if (y < 770 && turn.v > 0 !== d.up && turn.v) say(0, [`${d.up ? '不過' : '還好'}${turn.l} ${money(turn.v)} ${d.up ? '💦' : '👍'}`], d.up ? GRN : RED); }
    return h;
  },
});
