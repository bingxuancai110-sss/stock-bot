/* 超市傳單 */
export default ({T, N, R, P, G, BG, top, money, pct, pick}) => ({
  name: '超市傳單', backdrop: '#6b5a00', use: ['bars', 'tree'],
  theme: {bg: '#ffdd00', ink: '#2a1a00', card: '#ffffff', up: '#e5232b', down: '#0f8a5e', acc: '#e5232b', radius: 14},
  say: d => ({steps: d.week ? '每日特價' : '每週特價', stocks: d.up ? '熱賣排行' : '出清排行'}),
  hero(d) {
    const items = top(d.stocks, 6), rows = Math.max(1, Math.ceil(items.length / 2)), hh = Math.min(164, (512 - (rows - 1) * 10) / rows);
    return BG('#ffdd00') + G('sway', G('pop', P('M195 42L215 70L250 57L254 92L292 94L276 122L310 142L276 160L292 190H98L114 160L80 142L114 122L98 94L136 92L140 57L175 70Z', d.up ? '#e5232b' : '#0f8a5e') + T(195, 124, d.B, 26, '#fff', {a: 'middle'}) + T(195, 166, pick(d, '賺翻天', '跳樓大拍賣'), 34, '#ffdd00', {a: 'middle', mw: 176}), {at: .1, dur: .8}), {n: 3, o: '195,130'})
      + items.map((s, i) => { const lone = items.length % 2 && i === items.length - 1, x = lone ? 14 : 14 + i % 2 * 184, w = lone ? 362 : 178, y = 206 + Math.floor(i / 2) * (hh + 10), up = s.v > 0, c = up ? '#e5232b' : '#0f8a5e'; return G('pop', R(x, y, w, hh, '#fff', 14) + T(x + 14, y + 34, s.n, 21, '#111', {mw: s.p == null ? w - 28 : w - 92}) + (s.p == null ? '' : R(x + w - 70, y + 10, 60, 30, c, 15) + T(x + w - 40, y + 31, (s.p >= 0 ? '↑' : '↓') + Math.abs(s.p).toFixed(0) + '%', 15, '#fff', {a: 'middle', mw: 52})) + T(x + w / 2, y + hh * .66, money(s.v), 38, c, {a: 'middle', ls: -1, mw: w - 24}) + T(x + w / 2, y + hh - 18, up ? '幫你多賺這麼多' : '讓你少掉這麼多', 13, '#888', {a: 'middle', w: 700}), {at: .35 + i * .12, dur: .6}); }).join('')
      + G('up', R(14, 734, 362, 84, d.up ? '#e5232b' : '#0f6b45', 16) + T(34, 770, '全館合計', 18, '#fff') + T(34, 800, `大盤 ${pct(d.mkt)}　你 ${pct(d.you)}`, 14, '#ffdd00', {w: 700, mw: 146}) + N(358, 794, d.total, 44, '#fff', {a: 'end', mw: 168}), {at: 1, dur: .5});
  },
});
