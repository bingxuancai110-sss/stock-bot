// 把山谷場景算成 static/creator/ 的兩段影片和一張靜態圖。需要 playwright 和 ffmpeg。
//   node scripts/creator_look/bake.js            全部重做 (約 2 分鐘)
// 時間表 (T0、T1、X0、X1、INTRO) 要和 static/creator-look.js 一致，光走到哪、山才會長到哪。
const { chromium } = require('playwright'), fs = require('fs'), path = require('path'), { execFileSync } = require('child_process');
const T0 = 1.25, T1 = 5.6, X0 = .067, X1 = .812, INTRO = 11, LOOP = 8, BLEND = 1.2, FPS = 30, W = 716, H = 966, JOBS = 4;
const out = path.join(__dirname, '../../static/creator'), tmp = fs.mkdtempSync('/tmp/creator-');
const total = Math.round((INTRO + LOOP + BLEND) * FPS);
function paint(o) { // 在頁面裡執行
  const { t, T0, T1, X0, X1, W, H } = o, clamp = v => Math.max(0, Math.min(1, v)), io = v => (v = clamp(v), v * v * (3 - 2 * v)), TB = T1 + .42;
  if (!window.gl) { window.cv = document.createElement('canvas'); cv.width = W; cv.height = H; window.gl = creatorScene(cv); window.view = document.getElementById('v').getContext('2d'); }
  const p = clamp((t - T0) / (T1 - T0)), hx = t > T0 ? X0 + (X1 - X0) * (.45 * p + .55 * io(p)) : -.2, after = clamp((t - T1) / 1.6);
  const day = .62 * io((t - T0 - .5) / (T1 - T0)) + .38 * io((t - TB) / 1.5), burst = t > TB ? Math.exp(-(t - TB) * 1.35) * clamp((t - TB) * 10) : 0;
  gl({ T: t + 20, HX: hx + after * .42, DAY: day, LIFE: 1, BURST: burst > .002 ? burst : 0, NIGHT: 1 - io(day * 1.35), WAVE: t > TB ? clamp((t - TB) / 2.3) : 0, PUSH: io((t - .4) / 6.4) });
  const x = view; x.drawImage(cv, 0, 0);
  const hush = clamp((t - T1 + .1) / .35) * (1 - clamp((t - TB) / .12)); if (hush > 0) { x.fillStyle = `rgba(4,2,14,${.42 * hush})`; x.fillRect(0, 0, W, H); }
  const k = (t - T1 - .3) / 5; // 飛鳥
  if (k > 0 && k < 1) { x.save(); x.scale(2, 2); x.lineCap = 'round'; x.strokeStyle = `rgba(24,12,30,${.85 * Math.min(1, k * 8, (1 - k) * 8)})`; x.lineWidth = 1.25; const w = W / 2, h = H / 2;
    for (let i = 0; i < 9; i++) { const px = w * (.12 + k * .72) + [0, -13, -26, -12, -25, -39, -52, -38, -66][i], py = h * (.655 - k * .10) + [0, -6, -12, 7, 14, -17, -22, 20, -28][i] + Math.sin(t * 1.6 + i) * 2, f = Math.sin(t * 9 + i * 1.3) * 2.6, s = 3.6 + (i % 3) * .5;
      x.beginPath(); x.moveTo(px - s, py - f); x.quadraticCurveTo(px - s * .4, py - 1.4, px, py); x.quadraticCurveTo(px + s * .4, py - 1.4, px + s, py - f); x.stroke(); } x.restore(); }
}
async function run(job) {
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: W, height: H } });
  await p.setContent(`<body style="margin:0"><canvas id="v" width="${W}" height="${H}" style="display:block"></canvas>`);
  await p.addScriptTag({ path: path.join(__dirname, 'scene.js') });
  for (let f = job; f < total; f += JOBS) { await p.evaluate(paint, { t: f / FPS, T0, T1, X0, X1, W, H }); await p.screenshot({ path: `${tmp}/${String(f).padStart(4, '0')}.png` }); }
  await b.close();
}
const ff = a => execFileSync('ffmpeg', ['-loglevel', 'error', '-y', ...a], { stdio: 'inherit' });
const enc = ['-c:v', 'libx264', '-preset', 'slow', '-profile:v', 'high', '-crf', '25', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-g', '60', '-an', '-movflags', '+faststart'];
const color = 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p';
Promise.all([...Array(JOBS).keys()].map(run)).then(() => {
  const seq = ['-framerate', String(FPS), '-i', `${tmp}/%04d.png`];
  ff([...seq, '-vf', color, '-frames:v', String(Math.round((INTRO + BLEND) * FPS)), ...enc, `${out}/genesis-intro.mp4`]);
  // 開場播到 INTRO + BLEND，正好接上循環段的第一格。
  // 循環段：最後 BLEND 秒疊回開頭，接縫看不出來
  const a = INTRO, z = INTRO + LOOP;
  ff([...seq, '-filter_complex', `[0]split[p][q];[p]trim=${a + BLEND}:${z + BLEND},setpts=PTS-STARTPTS[m];[q]trim=${a}:${a + BLEND},setpts=PTS-STARTPTS[h];[m][h]xfade=transition=fade:duration=${BLEND}:offset=${LOOP - BLEND},${color}[v]`, '-map', '[v]', ...enc, `${out}/genesis-loop.mp4`]);
  ff(['-i', `${tmp}/${String(Math.round((a + BLEND) * FPS)).padStart(4, '0')}.png`, '-c:v', 'libwebp', '-quality', '80', `${out}/genesis-day.webp`]);
  ff(['-i', `${tmp}/0000.png`, '-c:v', 'libwebp', '-quality', '80', `${out}/genesis-night.webp`]);
  fs.rmSync(tmp, { recursive: true });
});
