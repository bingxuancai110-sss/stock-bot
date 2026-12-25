/* 年度回顧「你走過的這座山」：山的高低就是這一年的累計報酬，小人舉著當年的牌子走完。
   第二年起，開場先把去年的牌子插在地上、拔起今年的，再往前走。
   每一格都由時間 t 算出來。 */
const cl = x => Math.max(0, Math.min(1, x)), eo = x => 1 - Math.pow(1 - cl(x), 3), io = x => { x = cl(x); return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }, lerp = (a, b, u) => a + (b - a) * u;
const mix = (a, b, u) => { const p = s => [1, 3, 5].map(i => parseInt(s.slice(i, i + 2), 16)), A = p(a), B = p(b); return '#' + A.map((v, i) => Math.round(lerp(v, B[i], u)).toString(16).padStart(2, '0')).join(''); };
const rnd = n => { const x = Math.sin(n * 127.1) * 43758.5453; return x - Math.floor(x); };
const RED = '#e5383b', GRN = '#0f8a5e', INK = '#22263a';
/* 每個月的 [天空上, 天空下, 山上, 山下] */
const SEASON = {
  1: ['#8fb4dc', '#e6eef8', '#dfe7f2', '#9fb0ca'], 2: ['#a7c8ec', '#fbe9ef', '#a9c5a4', '#6f9474'], 3: ['#a9dcf6', '#ffeef3', '#8ccf8a', '#58a06a'], 4: ['#9adcf5', '#f2fbe8', '#74c27a', '#469a5c'],
  5: ['#86d3f3', '#eefae6', '#5cb46c', '#3a8c55'], 6: ['#74c7f2', '#e4f7ff', '#4fa965', '#2f7f4e'], 7: ['#5fbbf0', '#e2f6ff', '#4ba566', '#2c7a4c'], 8: ['#8fd3f4', '#e8f8ff', '#5fae6a', '#3f8a55'],
  9: ['#ffd59a', '#fff1d6', '#d98e3f', '#a9622e'], 10: ['#f4a988', '#fde3cf', '#b86b45', '#85472f'], 11: ['#6f7f9e', '#c3ccdc', '#6a6f86', '#494e66'], 12: ['#46566f', '#9aa8bf', '#8d98ad', '#68728a']};
const DUSK = ['#2d3f66', '#f2b880', '#e9eef7', '#aab8d4'];

export function mount(raw, kit, reduced) {
  const {money, pct} = kit, year = +raw.id.split(':')[1], NOW = String(year), NEXT = String(year + 1), veteran = !raw.late;
  const rows = [[raw.base, 0, 0, 0], ...raw.days.map(([d, v, y, m]) => [d, y || 0, m || 0, v || 0])], N = rows.length, hasMkt = raw.market != null;
  const on = i => rows[Math.max(0, Math.min(N - 1, Math.round(i)))][0], month = i => i <= 0 ? +rows[1][0].slice(5, 7) : +on(i).slice(5, 7), md = i => `${+on(i).slice(5, 7)}/${+on(i).slice(8)}`;
  const val = (k, i) => { const a = Math.max(0, Math.min(N - 1, Math.floor(i))), b = Math.min(N - 1, a + 1); return lerp(rows[a][k], rows[b][k], Math.max(0, i - a)); };
  const all = rows.flatMap(r => hasMkt ? [r[1], r[2]] : [r[1]]), hi = Math.max(...all), lo = Math.min(...all), span = Math.max(1, hi - lo);
  const STEP = Math.max(15, 900 / N), AHEAD = Math.ceil(270 / STEP), steep = Math.min(30, 300 / span), WX = i => i * STEP, WY = v => 470 - v * steep;
  const PX0 = 26, PX1 = 320, flat = Math.min(16, 190 / span), PY = v => 356 + (hi - v) * flat + Math.max(0, 190 - span * flat) / 2;

  // 天氣：這陣子從高點掉下來越多，雨越大。
  const storm = rows.map((_, i) => { const from = Math.max(...rows.slice(Math.max(0, i - 15), i + 1).map(r => r[1])); return cl((from - rows[i][1] - span * .08) / (span * .16)); });
  const stormAt = i => { let s = 0, n = 0; for (let k = Math.floor(i) - 4; k <= i + 4; k++) if (storm[k] != null) { s += storm[k]; n++; } return n ? s / n : 0; };
  const firsts = []; rows.forEach((r, i) => { if (i && (i === 1 || r[0].slice(5, 7) !== rows[i - 1][0].slice(5, 7))) firsts.push(i); });
  const marks = [...firsts.map(i => [i, SEASON[month(i)]]), [N - 1, DUSK]];
  const season = i => { let k = 0; while (k < marks.length - 2 && i > marks[k + 1][0]) k++; const [a, A] = marks[k], [b, B] = marks[Math.min(marks.length - 1, k + 1)], u = cl((i - a) / Math.max(1, b - a)); return A.map((c, j) => mix(c, B[j], u)); };

  // 每個月賺賠
  const months = firsts.map((a, k) => { const b = (firsts[k + 1] || N) - 1; return {m: month(a), i: b, v: rows.slice(a, b + 1).reduce((s, r) => s + r[3], 0)}; }), byMonth = [...months].sort((a, b) => a.v - b.v);
  const best = byMonth[byMonth.length - 1], worst = byMonth[0], wins = raw.stocks.filter(s => s[2] > 0), loses = raw.stocks.filter(s => s[2] < 0), win = wins[0], lose = loses[0];
  const top = rows.reduce((a, r, i) => r[1] > rows[a][1] ? i : a, 0), low = rows.reduce((a, r, i) => r[1] < rows[a][1] ? i : a, 0);
  let EV = [];
  if (months.length > 1) {
    EV.push({i: best.i, t: `${best.m} 月　${best.v >= 0 ? '最好的一個月' : '賠最少的一個月'}`, v: () => money(best.v), up: best.v >= 0});
    EV.push({i: worst.i, t: `${worst.m} 月　${worst.v < 0 ? '最難走的一個月' : '賺最少的一個月'}`, v: () => money(worst.v), up: worst.v >= 0});
  }
  if (top > 0 && rows[top][1] > span * .06) EV.push({i: top, t: `${md(top)}　攻上山頂`, v: () => pct(rows[top][1]), up: true, flag: '最高'});
  if (low > 0 && rows[low][1] < -span * .06) EV.push({i: low, t: `${md(low)}　全年谷底`, v: () => pct(rows[low][1]), up: false, flag: '谷底'});
  if (win) EV.push({i: Math.round(N * .4), t: `${kit.cut(win[1], 8)}　幫你賺最多`, v: () => money(win[2]), up: true});
  if (lose) EV.push({i: Math.round(N * .7), t: `${kit.cut(lose[1], 8)}　讓你賠最多`, v: () => money(lose[2]), up: false});
  EV.sort((a, b) => a.i - b.i);
  // 站和站之間留一點路；旗子一定插在真正的那一天
  const gap = Math.max(1, Math.floor(N / 22));
  EV.forEach((e, k) => { e.at = Math.max(e.i, k ? EV[k - 1].at + gap : 1); });
  EV.reduceRight((after, e) => (e.at = Math.max(1, Math.min(e.at, after - gap)), e.at), N - 1 + gap * .5);

  const HOLD = 1.7, INTRO = veteran ? 8.4 : 3, RUN = Math.min(32, 8 + N * .125), ZOOM = 2, SWAP = 5.4, seg = [], halts = [];
  { let t = INTRO, p = 0; [...EV.map(e => e.at), N - 1].forEach((s, k) => { const dur = Math.max(.4, RUN * (s - p) / (N - 1)); seg.push({t0: t, t1: t + dur, a: p, b: s}); t += dur; if (k < EV.length) { seg.push({t0: t, t1: t + HOLD, a: s, b: s, ev: k}); halts.push([t, t + HOLD]); t += HOLD; } p = s; }); }
  const ARR = seg[seg.length - 1].t1, T1 = ARR + 2.6, T2 = T1 + ZOOM;
  const pos = t => { if (t < INTRO) return {i: 0}; for (const s of seg) if (t < s.t1) return {i: lerp(s.a, s.b, s.ev != null ? 0 : (t - s.t0) / (s.t1 - s.t0)), ev: s.ev, e: t - s.t0, run: s.ev == null}; return {i: N - 1}; };

  const story = () => {
    const end = rows[N - 1][1], peak = rows[top][1], deep = rows[low][1];
    if (end >= 0) return low > 0 && deep < -3 && low < N * .8 ? `走過 ${+on(low).slice(5, 7)} 月的谷底，又爬了上來` : raw.market != null && raw.you > raw.market ? '一步一步走，走得比大盤還高' : '一步一步，走到比出發更高的地方';
    return top > 0 && peak > 1 ? `翻過 ${+on(top).slice(5, 7)} 月的山頂，走了一段下坡` : '這一年路不好走，你還是走到了';
  };

  let g;
  const FONT = 'Inter,"PingFang TC","Noto Sans TC","Noto Sans CJK TC","Microsoft JhengHei",system-ui,sans-serif', SERIF = '"Songti TC","Noto Serif TC","Noto Serif CJK TC",PMingLiU,serif';
  const txt = (t, x, y, s, c, o = {}) => {
    const set = size => { g.font = `${o.w || 900} ${size}px ${o.serif ? SERIF : FONT}`; };
    set(s);
    if (o.mw) { const w = g.measureText(t).width; if (w > o.mw) set(s * o.mw / w); }
    g.fillStyle = c; g.textAlign = o.a || 'left'; const keep = g.globalAlpha; g.globalAlpha = keep * (o.op ?? 1); g.fillText(t, x, y); g.globalAlpha = keep;
  };
  const rr = (x, y, w, h, r, c) => { g.fillStyle = c; g.beginPath(); g.roundRect(x, y, w, h, r); g.fill(); };
  const circ = (x, y, r, c) => { g.fillStyle = c; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); };
  const alpha = (a, draw) => { const keep = g.globalAlpha; g.globalAlpha = keep * cl(a); draw(); g.globalAlpha = keep; };
  function board(x, y, label, ang = 0, s = 1) { g.save(); g.translate(x, y); g.rotate(ang); g.scale(s, s); g.fillStyle = '#6b4226'; g.fillRect(-2.5, -62, 5, 64); rr(-27, -86, 54, 30, 6, '#8a5a32'); rr(-24, -83, 48, 24, 4, '#fff3d6'); txt(label, 0, -65, 16, '#3d2410', {a: 'center'}); g.restore(); }
  function walker(x, y, ph, s = 1, o = {}) {
    g.save(); g.translate(x, y); g.scale(s, s);
    if (o.sign) { board(-13, -26, o.sign, o.umbrella ? -.6 : -.36); g.strokeStyle = '#e63946'; g.lineWidth = 4; g.lineCap = 'round'; g.beginPath(); g.moveTo(-4, -36); g.lineTo(-15, -30); g.stroke(); }
    g.strokeStyle = INK; g.lineCap = 'round'; g.lineWidth = 5; const a = Math.sin(ph) * 8; g.beginPath(); g.moveTo(0, -20); g.lineTo(-a, 0); g.moveTo(0, -20); g.lineTo(a, 0); g.stroke();
    rr(-9, -44, 18, 27, 8, '#e63946'); rr(-17, -42, 10, 20, 4, '#ffd23f'); g.lineWidth = 4; g.strokeStyle = '#e63946'; g.beginPath();
    if (o.cheer) { if (!o.sign) { g.moveTo(-6, -38); g.lineTo(-18, -58); } g.moveTo(6, -38); g.lineTo(18, -58); } else if (o.umbrella) { g.moveTo(6, -36); g.lineTo(13, -42); } else { g.moveTo(5, -38); g.lineTo(12 + a * .4, -24); } g.stroke();
    circ(2, -53, 9, '#ffd9b0'); circ(5, -54, 1.4, INK); g.lineWidth = 1.6; g.strokeStyle = INK; g.beginPath(); o.sad ? g.arc(6, -46, 3, 3.5, 5.9) : g.arc(5, -51, 3, .3, 2.6); g.stroke(); rr(-9, -66, 22, 8, 4, INK);
    if (o.scarf) { rr(-8, -46, 18, 6, 3, '#2ec4b6'); g.fillStyle = '#2ec4b6'; g.beginPath(); g.moveTo(-6, -45); g.lineTo(-26, -40 + Math.sin(ph * .7) * 4); g.lineTo(-24, -33 + Math.sin(ph * .7) * 4); g.lineTo(-6, -40); g.fill(); }
    if (o.umbrella) { g.strokeStyle = INK; g.lineWidth = 2.4; g.beginPath(); g.moveTo(13, -42); g.lineTo(9, -84); g.stroke(); g.fillStyle = '#ffd23f'; g.beginPath(); g.arc(8, -80, 30, Math.PI, 0); g.fill(); g.fillStyle = '#f4a300'; g.beginPath(); g.arc(8, -80, 10, Math.PI, 0); g.fill(); }
    g.restore();
  }
  function signPost(x, y, t) { g.fillStyle = '#6b4226'; g.fillRect(x - 2.5, y - 34, 5, 36); rr(x - 24, y - 52, 48, 24, 5, '#c68a4e'); rr(x - 21, y - 49, 42, 18, 3, '#e0a868'); txt(t, x, y - 35, 12, '#3d2410', {a: 'center'}); }
  function bird(x, y, s, ph) { g.strokeStyle = INK; g.lineWidth = 2; g.lineCap = 'round'; const f = Math.sin(ph) * 4 * s; g.beginPath(); g.moveTo(x - 9 * s, y - f); g.quadraticCurveTo(x - 4 * s, y - 6 * s, x, y); g.quadraticCurveTo(x + 4 * s, y - 6 * s, x + 9 * s, y - f); g.stroke(); }
  function camp(x, y, t, s) {
    g.save(); g.translate(x, y); g.scale(s, s); g.fillStyle = '#2a9d8f'; g.beginPath(); g.moveTo(-30, 0); g.lineTo(-8, -32); g.lineTo(14, 0); g.fill(); g.fillStyle = '#17685f'; g.beginPath(); g.moveTo(-14, 0); g.lineTo(-8, -22); g.lineTo(-2, 0); g.fill();
    const f = 1 + Math.sin(t * 11) * .14; circ(28, -6, 14 * f, '#ffb70333'); g.fillStyle = '#ff7b00'; g.beginPath(); g.moveTo(21, 0); g.quadraticCurveTo(22, -10, 28, -19 * f); g.quadraticCurveTo(35, -9, 35, 0); g.fill(); circ(28, -4, 4, '#ffd60a'); g.strokeStyle = '#5b3a22'; g.lineWidth = 3; g.beginPath(); g.moveTo(19, 2); g.lineTo(37, -2); g.moveTo(19, -2); g.lineTo(37, 2); g.stroke(); g.restore();
  }
  function flagAt(x, y, c) { g.strokeStyle = INK; g.lineWidth = 3; g.beginPath(); g.moveTo(x, y); g.lineTo(x, y - 46); g.stroke(); g.fillStyle = c; g.beginPath(); g.moveTo(x, y - 46); g.lineTo(x + 28, y - 38); g.lineTo(x, y - 28); g.fill(); }
  const sky = (a, b) => { const s = g.createLinearGradient(0, 0, 0, 844); s.addColorStop(0, a); s.addColorStop(1, b); g.fillStyle = s; g.fillRect(0, 0, 390, 844); };
  const mound = (x, y, w, h) => { g.fillStyle = '#8d7a66'; g.beginPath(); g.ellipse(x, y, w, h, 0, Math.PI, 0); g.fill(); };

  /* 換牌子：插下去年的，拔起今年的 */
  function swap(t) {
    const old = String(year - 1), [a, b, c] = SEASON[1], G = 600, S = 2, sc = Math.max(0, t - 4.2) * 90;
    sky(a, b); circ(330, 290, 34, '#fff3b0'); g.fillStyle = c; g.fillRect(0, G, 390, 244); g.fillStyle = '#ffffff'; g.fillRect(0, G, 390, 4);
    for (let k = 0; k < 9; k++) { const x = ((k * 97 - sc * .8) % 520 + 520) % 520 - 60, y = G + 60 + rnd(k) * 150; g.fillStyle = '#5d7f8c'; g.beginPath(); g.moveTo(x, y - 34); g.lineTo(x + 13, y + 2); g.lineTo(x - 13, y + 2); g.fill(); g.fillStyle = '#fff'; g.beginPath(); g.moveTo(x, y - 34); g.lineTo(x + 6, y - 17); g.lineTo(x - 6, y - 17); g.fill(); }
    const hx = lerp(124, 140, io(t / 1.2)), lift = io((t - 2.7) / .5);
    if (t >= 2) board(72 - sc, G + lerp(-14, 0, eo((t - 2) / .25)), old, 0, S);
    if (t < 3.2) { mound(228, G + 2, 28, 10); board(228, G - lift * 44 + 22 * (1 - lift), NOW, t > 2.4 ? Math.sin(t * 40) * .05 * (1 - lift) : 0, S); }
    if (t > 2.7 && t < 3.9) for (let k = 0; k < 14; k++) { const u = t - 2.7; circ(228 + (rnd(k) - .5) * 260 * u, G - rnd(k + 3) * 180 * u + 320 * u * u, 3 + rnd(k + 7) * 3, '#6b4226'); }
    if (t >= 1.2 && t < 2) { const u = io((t - 1.2) / .8); board(lerp(hx - 26, 72, u), G - lerp(52, 14, u), old, lerp(-.36, 0, u), S); }
    walker(hx, G, t < 1.2 || t > 4.2 ? t * 12 : 0, S, {sign: t < 1.2 ? old : undefined, cheer: t >= 3.2 && t < 4.2, scarf: true});
    if (t >= 3.2) { const u = io((t - 3.2) / .5); if (t < 4.2) board(lerp(228, hx + 40, u), G - lerp(44, 104, u), NOW, 0, S); else { const v = io((t - 4.2) / .4); board(lerp(hx + 40, hx - 26, v), G - lerp(104, 52, v), NOW, -.36 * v, S); } }
    txt(`${NOW} 年度回顧`, 195, 120, 20, '#14325c', {a: 'center', serif: 1}); txt(t < 2 ? `先把 ${old} 插在這裡` : t < 4.2 ? `拔起 ${NOW}` : '繼續往前走', 195, 190, 34, '#14325c', {a: 'center'});
  }

  function render(t) {
    if (veteran && t < SWAP) { swap(t); return; }
    const P = pos(t), i = P.i, [sk1, sk2, h1, h2] = season(i), m = month(i), wet = stormAt(i), cold = m >= 11 || m <= 2, z = io((t - T1) / ZOOM);
    sky(sk1, sk2);
    if (z > 0) for (let k = 0; k < 46; k++) alpha(z * (.35 + .65 * Math.abs(Math.sin(t * 1.6 + k))), () => circ(rnd(k + 40) * 390, rnd(k + 70) * 330, .8 + rnd(k + 90), '#ffffff'));
    circ(lerp(336, 352, z), lerp(lerp(200, 330, cl((hi - val(1, i)) / span)), 74, z), lerp(32, 15, z), cold ? '#f3f1e4' : '#fff3b0');
    for (let k = 0; k < 6; k++) { const x = ((rnd(k) * 600 - i * 3 - t * 8) % 520 + 520) % 520 - 60, y = 150 + rnd(k + 9) * 130, c = mix('#ffffff', '#4b556e', wet); alpha(.75 * (1 - z), () => { circ(x, y, 18, c); circ(x + 22, y - 8, 26, c); circ(x + 48, y, 17, c); rr(x - 14, y, 76, 18, 9, c); }); }
    const camX = WX(i) - 150, camY = WY(val(1, i)) - 560, X = k => lerp(WX(k) - camX, PX0 + (PX1 - PX0) * k / (N - 1), z), Y = v => lerp(WY(v) - camY, PY(v), z);
    alpha(.35 * (1 - z), () => { g.fillStyle = h1; g.beginPath(); g.moveTo(0, 844); for (let x = 0; x <= 390; x += 10) { const w = x + i * 4; g.lineTo(x, 600 + Math.sin(w / 70) * 46 + Math.sin(w / 29) * 14); } g.lineTo(390, 844); g.fill(); });
    const near = z > 0 ? 0 : Math.max(0, Math.floor(i - 180 / STEP));       // 畫面左邊以外的不用畫
    if (hasMkt) { g.setLineDash([3, 7]); g.strokeStyle = '#ffffff'; g.lineWidth = 3; g.beginPath(); for (let k = near; k <= Math.min(N - 1, i + AHEAD * .8 + z * N); k++) k > near ? g.lineTo(X(k), Y(rows[k][2])) : g.moveTo(X(k), Y(rows[k][2])); g.stroke(); g.setLineDash([]); }
    const upto = z > 0 ? N - 1 : Math.min(N - 1, i + AHEAD), hill = g.createLinearGradient(0, 330, 0, 844); hill.addColorStop(0, h1); hill.addColorStop(1, h2);
    { const base = lerp(1400, 624, z), left = near ? X(near) : X(0) - 260 * (1 - z), right = X(upto) + (upto >= N - 1 ? 300 * (1 - z) : 0); g.beginPath(); g.moveTo(left, base); g.lineTo(left, Y(rows[near][1])); for (let k = near; k <= upto; k++) g.lineTo(X(k), Y(rows[k][1])); g.lineTo(X(upto), Y(val(1, upto))); g.lineTo(right, Y(val(1, upto))); g.lineTo(right, base); g.closePath(); g.fillStyle = hill; g.fill(); }
    g.strokeStyle = z > .5 ? '#e63946' : '#ffffff'; g.lineWidth = 4; g.lineJoin = 'round'; g.beginPath(); for (let k = near; k <= upto; k++) k > near ? g.lineTo(X(k), Y(rows[k][1])) : g.moveTo(X(k), Y(rows[k][1])); g.stroke();
    if (z < 1) alpha(1 - z, () => {
      for (let q = Math.ceil((near * STEP) / 45); q * 45 < upto * STEP; q++) {
        const k = (q * 45 + rnd(q) * 20) / STEP, x = X(k), y = Y(val(1, k)) + 24 + rnd(q + 3) * 90, s = (.7 + rnd(q + 5) * .6) * (1 - z), mm = month(k);
        if (x < -30 || x > 420) continue;
        if (mm > 2 && mm < 10) { circ(x, y - 18 * s, 13 * s, mm === 3 ? '#f4a6c0' : mm < 9 ? '#2f7d4f' : '#d9752f'); rr(x - 2 * s, y - 8 * s, 4 * s, 14 * s, 1, '#5b3a22'); }
        else { g.fillStyle = mm === 10 ? '#6d4a3a' : '#3d5a6c'; g.beginPath(); g.moveTo(x, y - 34 * s); g.lineTo(x + 13 * s, y + 2); g.lineTo(x - 13 * s, y + 2); g.fill(); if (mm !== 10) { g.fillStyle = '#fff'; g.beginPath(); g.moveTo(x, y - 34 * s); g.lineTo(x + 6 * s, y - 17 * s); g.lineTo(x - 6 * s, y - 17 * s); g.fill(); } }
      }
      firsts.forEach(k => { if (k > 1 && k >= near && k <= upto) signPost(X(k), Y(rows[k][1]) + 2, `${month(k)}月`); });
      if (cold) for (let k = Math.max(0, i - 210 / STEP), n = 0; k < i - 12 / STEP; k += 10 / STEP, n++) alpha(.55, () => { const q = Math.round(k * STEP / 10); g.fillStyle = '#4a5578'; g.beginPath(); g.ellipse(X(k), Y(val(1, k)) + 7 + q % 2 * 5, 4, 2.2, 0, 0, 7); g.fill(); });
      if (!cold && wet < .4) for (let k = 0; k < 4; k++) bird(((t * 26 + k * 34 - i * 2) % 520 + 520) % 520 - 60, 188 + k * 13 + k % 2 * 10 + Math.sin(t + k) * 6, 1 - k * .1, t * 9 + k);
    });
    if (upto >= N - 1) camp(X(N - 1) - 34, Y(rows[N - 1][1]) + 2, t, z > 0 ? lerp(1, .55, z) : 1);
    // 前面地上插著明年的牌子
    if (z < 1 && upto >= N - 1 && WX(N - 1) - WX(i) < 135) alpha(1 - z, () => { const x = X(N - 1) + 78, y = Y(rows[N - 1][1]); mound(x, y + 1, 16, 6); board(x, y, NEXT, Math.sin(t * 3) * .03, 1.15); for (let k = 0; k < 5; k++) { const a = t * 1.5 + k * 1.26; alpha(.4 + .6 * Math.abs(Math.sin(t * 4 + k)), () => circ(x + Math.cos(a) * 42, y - 82 + Math.sin(a) * 30, 2.6, '#ffe66d')); } });
    EV.forEach(e => { if (e.flag && (i >= e.i || z > 0) && e.i >= near) flagAt(X(e.i), Y(rows[e.i][1]), e.up ? RED : GRN); });
    if (z < 1) alpha(1 - z, () => {
      const e = P.ev != null && EV[P.ev];
      walker(X(i), Y(val(1, i)) - 2, P.run ? t * 14 : 0, 1, {sign: NOW, cheer: e && e.up, sad: e && !e.up, umbrella: wet > .4 && !cold && !(e && e.up), scarf: cold});
      const k = i + 135 / STEP;
      if (hasMkt && t > INTRO && k < N - 1) { rr(X(k) - 24, Y(val(2, k)) - 30, 48, 22, 11, '#ffffffdd'); txt('大盤', X(k), Y(val(2, k)) - 14, 12, '#33405a', {a: 'center'}); }
      for (let q = 0; q < 60; q++) {
        const x = rnd(q) * 420 - 10, y = (rnd(q + 2) * 844 + t * (60 + rnd(q + 1) * 80) * (wet > .4 && !cold ? 4 : 1)) % 844;
        if (cold) circ(x + Math.sin(t * 2 + q) * 8, y, 1.5 + rnd(q + 4) * 2, '#ffffff');
        else if (wet > .4) { g.strokeStyle = '#dbeafecc'; g.lineWidth = 2; g.beginPath(); g.moveTo(x, y); g.lineTo(x - 4, y + 14); g.stroke(); }
        else if ((m === 9 || m === 10 || m === 3 || m === 4) && q < 20) { g.save(); g.translate(x + Math.sin(t + q) * 20, y); g.rotate(t * 2 + q); rr(-4, -2, 9, 5, 2, m < 5 ? '#f7b3cb' : '#e9863a'); g.restore(); }
      }
    });
    if (t >= INTRO && z < 1) alpha(cl((t - INTRO) / .4) * (1 - z), () => {
      const me = val(1, i), mk = val(2, i); rr(16, 48, 358, 86, 22, '#ffffffee'); txt(md(i), 34, 101, 25, INK);
      txt('你', hasMkt ? 238 : 354, 80, 12, '#7a8296', {a: 'right', w: 700}); txt(pct(me), hasMkt ? 238 : 356, 112, 27, me >= 0 ? RED : GRN, {a: 'right'});
      if (hasMkt) { txt('大盤', 354, 80, 12, '#7a8296', {a: 'right', w: 700}); txt(pct(mk), 356, 112, 27, mk >= 0 ? RED : GRN, {a: 'right', mw: 108}); }
    });
    const card = (a, s, title, big, c) => { g.save(); g.globalAlpha = cl(a); g.translate(195, 232); g.scale(s, s); rr(-160, -62, 320, 124, 24, '#fffdf6'); rr(-160, -40, 7, 80, 3, c); txt(title, 0, -24, 19, INK, {a: 'center', mw: 290}); txt(big, 0, 38, 50, c, {a: 'center', mw: 290}); g.restore(); };
    if (P.ev != null) { const e = EV[P.ev]; card(eo(P.e / .3) * cl((HOLD - P.e) / .2), .85 + .15 * eo(P.e / .35), e.t, e.v(), e.up ? RED : GRN); }
    if (t > ARR && t < T1) card(eo((t - ARR) / .35) * cl((T1 - t) / .25), 1, '前面插著一塊牌子', NEXT, '#e63946');
    if (t < INTRO) { const u = veteran ? t - SWAP : t, a = cl((INTRO - t) / .35); txt(NOW, 195, 196, 100, '#14325c', {a: 'center', op: a * eo(u / .5)}); txt('你走過的這座山', 195, 250, 32, '#14325c', {a: 'center', serif: 1, op: a * eo((u - .4) / .5)}); txt(raw.late ? `${md(0)} 出發　紀錄從這天開始` : '從 1 月出發，走到 12 月', 195, 290, 14, '#2c5078', {a: 'center', w: 700, op: a * eo((u - .9) / .5)}); }
    if (t > T2) {
      const u = t - T2, p = k => eo((u - k) / .5), W = '#ffffff';
      txt(`${NOW} 年度回顧`, 195, 88, 18, W, {a: 'center', op: p(0), serif: 1}); txt(money(raw.total), 195, 166, 68, W, {a: 'center', op: p(.15), mw: 350}); txt(story(), 195, 200, 15, '#ffffffdd', {a: 'center', w: 700, op: p(.35), mw: 350});
      alpha(p(.5), () => { const solo = !hasMkt; rr(solo ? 112 : 24, 226, 166, 38, 19, '#ffffffee'); txt(`你 ${pct(raw.you)}`, solo ? 195 : 107, 252, 18, raw.you >= 0 ? RED : GRN, {a: 'center'}); if (!solo) { rr(200, 226, 166, 38, 19, '#ffffff55'); txt(`大盤 ${pct(raw.market)}（虛線）`, 283, 251, 15, W, {a: 'center', mw: 150}); } });
      const x = X(N - 1), y = Y(rows[N - 1][1]);
      alpha(p(.3), () => { g.strokeStyle = W; g.lineWidth = 4; g.beginPath(); g.moveTo(x, y); g.lineTo(372, y); g.stroke(); walker(x - 4, y - 2, t * 2, .7, {sign: NOW, scarf: true}); board(x + 36, y, NEXT, 0, .72); });
      EV.forEach(e => { if (e.flag && e.i < N * .92) txt(e.flag, X(e.i), Y(rows[e.i][1]) + (e.up ? -54 : 22), 13, W, {a: 'center', op: p(1)}); });
      const facts = [win ? ['最賺', win[1], win[2]] : null, lose ? ['最賠', lose[1], lose[2]] : null, ...(months.length > 1 ? [['最好的月', `${best.m} 月`, best.v], ['最慘的月', `${worst.m} 月`, worst.v]] : [])].filter(Boolean), high = facts.length > 2 ? 104 : 58;
      if (facts.length) alpha(p(.8), () => { rr(16, 660, 358, high, 22, '#ffffffee'); facts.forEach(([a, b, v], k) => { const fx = 34 + k % 2 * 178, fy = 684 + Math.floor(k / 2) * 48; alpha(p(.9 + k * .1), () => { txt(`${a}　${kit.cut(b, 6)}`, fx, fy, 13, '#5b647a', {w: 700, mw: 150}); txt(money(v), fx, fy + 22, 19, v >= 0 ? RED : GRN, {mw: 150}); }); }); });
      txt(`${NEXT}，下一座山見`, 195, 804, 19, W, {a: 'center', serif: 1, op: p(1.6)});
    }
  }

  const E = EV.length, chapter = t => { const k = halts.findIndex(h => t < h[1]); return k < 0 ? E : k; }, starts = n => n <= 0 ? 0 : n >= E ? T1 : Math.max(halts[n - 1][1], halts[n][0] - 1.2);
  let still = 0;
  const paint = (canvas, scale, t) => { canvas.width = 390 * scale; canvas.height = 844 * scale; g = canvas.getContext('2d'); g.setTransform(scale, 0, 0, scale, 0, 0); g.globalAlpha = 1; render(t); };
  let view;
  return {
    back: '#101a2b', count: E + 1, w: 390, h: 844, length: T2 + 4,
    show(host, n) {
      still = n;
      if (!view || !host.contains(view)) {
        host.innerHTML = `<canvas width="780" height="1688" role="img"></canvas>`; view = host.firstChild;
        view.setAttribute('aria-label', `${NOW} 年度回顧，總共 ${money(raw.total)}，你 ${pct(raw.you)}，大盤 ${pct(raw.market)}。${EV.map(e => e.t + ' ' + e.v()).join('；')}`);
      }
      return starts(n);
    },
    draw(t) {
      g = view.getContext('2d'); g.setTransform(2, 0, 0, 2, 0, 0); g.globalAlpha = 1;
      if (reduced) { render(still >= E ? T2 + 9 : halts[still][0] + .8); return still; }
      render(t);
      return chapter(t);
    },
    hop(t) { const k = chapter(t); return k < E ? (t < halts[k][0] - .05 ? halts[k][0] - .05 : null) : t < T1 ? T1 : t < T2 ? T2 : null; },
    /* 存圖永遠存走完的那張海報 */
    async image() { const canvas = document.createElement('canvas'); paint(canvas, 3, T2 + 9); return canvas; },
  };
}
