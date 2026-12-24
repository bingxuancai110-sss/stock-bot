/* 像素遊戲：你打魔王 */
export default ({T, N, R, G, BG, abs, money, short, pct, pick}) => {
  const W = '#fff', K = '#181425', F = {f: 'pixel', w: 400};
  const sprite = (x, y, s, map, pal) => map.map((r, j) => [...r].map((ch, i) => pal[ch] ? R(x + i * s, y + j * s, s + .5, s + .5, pal[ch]) : '').join('')).join('');
  const box = (x, y, w, h) => R(x, y, w, h, K) + R(x + 5, y + 5, w - 10, h - 10, W) + R(x + 10, y + 10, w - 20, h - 20, K);
  const HERO = ['..rrrr..', '.rrrrrr.', '.hfkfk..', '.hffff..', '..bbbb..', '.bbbbbb.', 'f.bbbb.f', '..b..b..', '.kk..kk.'], BOSS = ['g......g', 'gg....gg', '.gggggg.', 'ggwggwgg', 'ggkggkgg', 'gggggggg', 'g.wwww.g', '.gggggg.', '.gg..gg.'];
  const CHEST = ['.oooooo.', 'oyyyyyyo', 'oyyyyyyo', 'oookkooo', 'oyykkyyo', 'oyyyyyyo', 'oyyyyyyo', 'oooooooo'];
  return {
    name: '像素遊戲', backdrop: '#1b2e6b', use: ['bars', 'bars'],
    theme: {bg: '#5c94fc', ink: W, titleInk: W, card: K, up: '#ff5d5d', down: '#38b764', onUp: '#ff8f8f', onDown: '#6df09a', edge: W, edgeW: 4, radius: 0, f: 'pixel', soft: '#9aa4c7'},
    say: d => ({steps: `每${d.week ? '天' : '週'}的戰鬥紀錄`, stocks: d.up ? '寶物清單' : '誰打你最痛？'}),
    hero(d) {
      const n = d.steps.length, life = Math.max(1, Math.min(13, Math.round(14 * (d.up ? 1 : d.to / Math.max(d.from, 1))))), gap = Math.min(46, 200 / n);
      const word = v => v > 0 ? (v === d.best.v ? '大補血' : '回血') : v < 0 ? (v === d.worst.v ? '重擊' : '中招') : '閃過';
      let h = BG('#5c94fc') + T(195, 100, pick(d, `${d.B}過關！`, `${d.B}挑戰失敗`), 36, W, {a: 'middle', ...F}) + box(20, 128, 350, 150) + T(40, 172, '你的血量', 20, W, F) + T(350, 172, abs(d.to), 20, W, {a: 'end', mw: 170, ...F});
      for (let i = 0; i < 14; i++) h += G(i < life ? 'fade' : 'blink', R(40 + i * 22, 190, 18, 30, i < (d.up ? 14 : life) ? '#3ddc6a' : '#44415a'), {at: .2 + i * .05, dur: .1, n: i});
      h += N(40, 256, d.total, 25, d.up ? '#ffe45c' : '#ff6b6b', {pre: pick(d, '得到金幣 ', '受到傷害 '), mw: 310, ...F});
      h += G('shake', G('bob', sprite(48, 322, 11, HERO, {r: '#e43b44', h: '#733e39', f: '#f6c59f', k: K, b: '#2450c8'}), {n: 5, o: '0,0'}), {n: d.up ? 0 : 5, o: '0,0'})
        + G('bob', d.up ? sprite(236, 314, 13, CHEST, {o: '#8a4b1f', y: '#ffc93c', k: K}) : sprite(232, 304, 13, BOSS, {g: '#38b764', w: W, k: K}), {n: d.up ? 3 : -8, o: '0,0'});
      h += T(92, 446, '你', 20, W, {a: 'middle', ...F}) + T(284, 446, pick(d, `寶箱 ${d.top.n}`, `魔王 ${d.top.n}`), 20, W, {a: 'middle', mw: 190, ...F}) + T(284, 474, pick(d, '掉寶 ', '傷害 ') + money(d.top.v), 18, '#ffe45c', {a: 'middle', mw: 190, ...F});
      h += box(20, 494, 350, 238) + d.steps.map((s, i) => G('left', T(44, 494 + 30 + gap * (i + .5), `${s.s}　${word(s.v)}`, 21, s.v > 0 ? '#ff9d9d' : '#8ef58e', {mw: 170, ...F}) + T(348, 494 + 30 + gap * (i + .5), money(s.v), 21, s.v > 0 ? '#ff9d9d' : '#8ef58e', {a: 'end', mw: 130, ...F}), {at: .7 + i * .25, dur: .2, n: 12})).join('');
      let floor = R(0, 752, 390, 8, '#38b764'); for (let i = 0; i < 13; i++) floor += R(i * 32, 760, 30, 30, '#c84c0c') + R(i * 32 - 16, 794, 30, 30, '#c84c0c') + R(i * 32, 828, 30, 30, '#c84c0c');
      return h + `<g data-still>${floor}</g>` + R(56, 762, 278, 34, K) + T(195, 786, `你 ${pct(d.you)}　大盤 ${pct(d.mkt)}`, 20, W, {a: 'middle', ...F});
    },
  };
};
