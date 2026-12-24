/* 電影海報 */
export default ({T, N, R, C, P, G, BG, grad, cut, pct, money, pick, glow}) => ({
  name: '電影海報', backdrop: '#1a0f18', use: ['line', 'podium'],
  theme: d => d.up ? {bg: '#ffe3b8', ink: '#4a1d14', card: '#fff6e6', up: '#d4452c', down: '#3f7a5c', f: 'serif', radius: 6} : {bg: '#2a1a2e', ink: '#fff4e2', card: '#3b2840', up: '#e8604c', down: '#2f9e6e', f: 'serif', radius: 6, soft: '#b79fbd'},
  say: d => ({steps: '劇情起伏', stocks: d.up ? '領銜主演' : '大反派是誰？'}),
  hero(d) {
    const cast = d.side.slice(0, 3).map(s => s.n).join(' · '), S = {f: 'serif'}, ink = '#fff4e2', land = d.up ? '#5a1f16' : '#1b1023';
    const [name, en] = d.up ? (d.big ? ['大豐收', 'THE  GOLDEN  RUN'] : ['小確幸', 'A  LITTLE  WIN']) : (d.big ? [d.week ? '暴風週' : '暴風月', d.week ? 'THE  STORM  WEEK' : 'THE  STORM  MONTH'] : ['微涼的風', 'A  GENTLE  FALL']);
    const line = d.up ? (d.lead >= 0 ? '「他等這一天，等很久了。」' : '「贏了錢，卻輸給了大盤。」') : (d.lead >= 0 ? '「全世界都在跌，他跌得最少。」' : '「他只是想小賺一點，沒想到…」');
    return grad('mv', ...(d.up ? ['#f7b733', '#e2572b', '#7a2417'] : ['#8c2f39', '#2a1a2e'])) + BG('url(#mv)') + G('up', C(195, 322, 120, d.up ? '#fff0b8' : '#f4d8a8'), {at: .1, dur: 1.6, n: 150})
      + `<g data-still>${P('M0 514L90 414L160 474L260 374L390 494V844H0Z', land)}</g>` + G('fade', P('M176 468L195 396L214 468Z', land) + C(195, 384, 13, land) + (d.up ? P('M186 412L166 372M204 412L224 372', 'none', `stroke="${land}" stroke-width="8" stroke-linecap="round"`) : ''), {at: .7})
      + (d.up ? '' : Array.from({length: 26}, (_, i) => G('rain', P(`M${(i * 61) % 400} ${70 + (i * 97) % 420}l-7 18`, 'none', 'stroke="#ffffff55" stroke-width="2"'), {n: i, o: '0,0'})).join(''))
      + T(195, 88, '台股 BOT 影業　出品', 14, '#fbe3b6', {a: 'middle', w: 700, ls: 3}) + G('fade', T(195, 586, name, 76, ink, {a: 'middle', ls: 6, mw: 340, ...S}), {at: .5, dur: 1}) + T(195, 622, en, 16, '#ffc27a', {a: 'middle', ls: 4, mw: 330})
      + T(195, 668, line, 16, ink, {a: 'middle', w: 700, mw: 340}) + T(118, 700, '票房', 14, '#fbe3b6', {a: 'middle', w: 700}) + N(118, 732, d.total, 28, glow(d.total), {a: 'middle', mw: 180}) + T(290, 700, '影評', 14, '#fbe3b6', {a: 'middle', w: 700}) + T(290, 732, pct(d.you), 28, glow(d.you), {a: 'middle', mw: 140})
      + T(195, 770, `領銜主演　${cast}`, 14, '#fbe3b6', {a: 'middle', w: 700, mw: 350}) + T(195, 802, `${d.range}　全台上映　大盤 ${pct(d.mkt)}`, 13, '#e9cdbd', {a: 'middle', w: 700, mw: 350});
  },
});
