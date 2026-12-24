/* 四格漫畫 */
export default ({T, N, R, C, P, G, BG, money, short, pick, both, tone, glow}) => {
  const K = '#111', E = `stroke="${K}" stroke-width="5" fill="none" stroke-linecap="round" stroke-linejoin="round"`;
  const face = (x, y, r, m, c = '#ffd23f') => C(x, y, r, c, `stroke="${K}" stroke-width="5"`) + (m ? `<path d="M${x - r * .5} ${y - r * .2}q${r * .14} ${-r * .2} ${r * .28} 0M${x + r * .22} ${y - r * .2}q${r * .14} ${-r * .2} ${r * .28} 0M${x - r * .45} ${y + r * .2}q${r * .45} ${r * .5} ${r * .9} 0" ${E}/>`
    : `<path d="M${x - r * .52} ${y - r * .32}l${r * .26} ${r * .2}l${-r * .26} ${r * .16}M${x + r * .52} ${y - r * .32}l${-r * .26} ${r * .2}l${r * .26} ${r * .16}M${x - r * .4} ${y + r * .52}q${r * .4} ${-r * .42} ${r * .8} 0" ${E}/>` + G('drop', P(`M${x - r * .6} ${y + r * .1}q${-r * .16} ${r * .34} 0 ${r * .4}q${r * .16} ${-r * .06} 0 ${-r * .4}`, '#4aa8ff'), {at: 1.2, dur: .6, n: 12}));
  return {
    name: '四格漫畫', backdrop: '#3a3a3a', use: ['duel', 'bubbles'],
    theme: {bg: '#fff3c4', ink: K, card: '#ffffff', edge: K, edgeW: 5, radius: 4, up: '#ff5a5f', down: '#2a9d6f', acc: '#ffb703'},
    say: d => ({steps: '你和大盤比腕力', stocks: d.up ? '主角是誰？' : '反派是誰？'}),
    hero(d) {
      const s = [...d.steps], bigOne = s.reduce((a, b) => Math.abs(b.v) > Math.abs(a.v) ? b : a), n = s.length, talk = v => v > 0 ? (v === d.best.v ? '「太神啦！」' : '「穩了！」') : v < 0 ? (v === d.worst.v ? '「不要啊——」' : '「咦？」') : '「……」';
      const others = s.filter(q => q !== bigOne), cell = (x, y, w, h, q, at) => { const u = q.v > 0, side = h < 170, r = side ? h * .27 : Math.min(48, h * .17, w * .3), cx = side ? x + r + 18 : x + w / 2, cy = side ? y + h * .58 : y + h * .38; return G('pop', R(x, y, w, h, u ? '#ffe9e9' : '#dff3e8', 4, `stroke="${K}" stroke-width="5"`) + T(x + 14, y + 30, q.s, 19, K) + G('bob', face(cx, cy, r, u), {n: 3, o: '0,0'}) + (side ? T(x + w - 14, y + h * .56, short(q.v), 30, tone(q.v), {a: 'end', mw: w - r * 2 - 46}) + T(x + w - 14, y + h * .84, talk(q.v), 14, K, {a: 'end', mw: w - r * 2 - 40}) : T(x + w / 2, y + h - 48, short(q.v), 31, tone(q.v), {a: 'middle', mw: w - 20}) + T(x + w / 2, y + h - 18, talk(q.v), 15, K, {a: 'middle', mw: w - 14})), {at, dur: .5}); };
      let h = BG('#fff') + T(16, 86, d.week ? '我的一週' : '我的一個月', 34, K) + T(374, 86, d.range, 15, '#888', {a: 'end', w: 700});
      const row = Math.ceil(others.length / 2) || 1, hh = (384 - (row - 1) * 10) / row;
      others.forEach((q, i) => { const lone = others.length % 2 && i === others.length - 1; h += cell(i % 2 ? 200 : 14, 104 + Math.floor(i / 2) * (hh + 10), lone ? 362 : 176, others.length ? hh : 0, q, .15 + i * .18); });
      const y = others.length ? 498 : 104, H = others.length ? 214 : 600, u = bigOne.v > 0;
      h += G('pop', R(14, y, 362, H, u ? '#ffd23f' : '#1d2b3a', 4, `stroke="${K}" stroke-width="5"`) + (u ? '' : G('blink', P(`M306 ${y + 2}L276 ${y + 46}H300L270 ${y + 94}`, 'none', 'stroke="#ffd23f" stroke-width="12" stroke-linejoin="round"'), {o: '0,0'})) + T(34, y + 38, bigOne.l, 20, u ? K : '#fff') + G('shake', face(104, y + H / 2 + 18, 58, u, u ? '#fff' : '#9fc3ff'), {n: u ? 0 : 3, o: '0,0'})
        + N(358, y + H - 66, bigOne.v, 48, u ? '#c1121f' : '#7ee0a6', {a: 'end', ls: -2, mw: 184}) + T(358, y + H - 28, talk(bigOne.v), 18, u ? K : '#fff', {a: 'end'}), {at: .8, dur: .6});
      return h + G('pop', R(14, 722, 362, 96, d.up ? '#ffe9e9' : '#fff3c4', 4, `stroke="${K}" stroke-width="5"`) + T(34, 760, `${d.W}加起來`, 17, K, {w: 700}) + N(358, 768, d.total, 38, tone(d.total), {a: 'end', mw: 210}) + T(358, 800, both(d), 14, K, {a: 'end', w: 700}), {at: 1.2, dur: .6});
    },
  };
};
