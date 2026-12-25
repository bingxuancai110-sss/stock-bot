/* 工程藍圖：每一檔疊起來就是總額 */
export default ({T, N, R, L, G, BG, top, abs, money, pct, pick}) => {
  const W = '#eaf4ff', Y = '#ffe566', sheet = () => BG('#1f5fa8') + `<g data-still>${Array.from({length: 14}, (_, i) => R(i * 30, 0, 1, 844, '#ffffff22')).join('')}${Array.from({length: 29}, (_, i) => R(0, i * 30, 390, 1, '#ffffff22')).join('')}</g>`;
  return {
    name: '工程藍圖', backdrop: '#0d2f57', use: ['bars', 'tree'],
    theme: {ink: W, titleInk: W, card: '#1a5190', up: '#ff7b72', down: '#38b48b', onUp: '#ffb3ab', onDown: '#8ff0cb', soft: '#9cc3ea', edge: W, edgeW: 1.5, acc: Y, radius: 0, paint: sheet},
    say: d => ({steps: d.week ? '每日施工進度' : '每週施工進度', stocks: '用料配置圖'}),
    hero(d) {
      const items = top(d.side, 7), H = 470, low = 26, sum = items.reduce((a, s) => a + Math.abs(s.v), 0) || 1, free = H - low * items.length, other = d.stocks.length - d.side.length;
      let y = 152, h = sheet() + `<g data-still>${R(16, 54, 358, 752, 'none', 0, `stroke="${W}" stroke-width="2"`)}</g>` + T(32, 96, pick(d, '獲利結構圖', '虧損結構圖'), 28, W) + T(32, 122, `圖號 ${d.week ? 'W' : 'M'}-${d.no}　比例：高度＝金額`, 13, '#bcd8f5', {w: 700});
      (d.up ? [...items].reverse() : items).forEach((s, i, all) => { const hh = low + free * Math.abs(s.v) / sum, at = d.up ? .2 + (all.length - i) * .16 : .2 + i * .16; h += G(d.up ? 'up' : 'drop', R(60, y, 130, hh, d.up ? '#ff7b7230' : '#ffffff18', 0, `stroke="${W}" stroke-width="2"`), {at, dur: .5}) + G('fade', L(190, y + hh / 2, 216, y + hh / 2, W, 1.5) + T(224, y + hh / 2 + 5, s.n, 16, W, {mw: 66}) + T(360, y + hh / 2 + 5, money(s.v), 16, Y, {a: 'end', mw: 66}), {at: at + .3}); y += hh; });
      return h + L(42, 152, 42, 622, W, 2) + L(34, 152, 50, 152, W, 2) + L(34, 622, 50, 622, W, 2) + `<g transform="rotate(-90 32 390)" data-still>${T(32, 395, `總高 ${abs(d.sideTotal)}`, 15, Y, {a: 'middle'})}</g>`
        + L(32, 654, 358, 654, W, 2) + T(32, 694, other ? `扣掉 ${other} 檔${pick(d, '賠錢', '賺錢')}的，總計` : '總計', 17, W, {mw: 166}) + N(358, 698, d.total, 36, Y, {a: 'end', mw: 148}) + T(32, 738, `大盤 ${pct(d.mkt)}`, 17, W) + T(358, 738, `你 ${pct(d.you)}`, 17, Y, {a: 'end'}) + T(32, 780, `結論：${d.top.n}是最大${pick(d, '支柱', '承重點')}`, 17, W, {mw: 326});
    },
  };
};
