// 把八套勳章獎勵的主卡場景算成 static/medal-scenes/ 的影片和靜態圖。需要 playwright 和 ffmpeg。
//   node scripts/medal_scenes/bake.js              全部重做 (約 50 分鐘)
//   node scripts/medal_scenes/bake.js forest,sea   只重做這幾套
// 影片重做後要把 static/medal-scene.js 的 V 加一。時間表 (T0、T1、X0、X1、INTRO) 要和 static/medal-scene.js 一致，光走到哪、世界才會長到哪。
const { chromium } = require('playwright'), fs = require('fs'), path = require('path'), { execFile } = require('child_process');
const T0 = 1.25, T1 = 5.6, X0 = .067, X1 = .812, INTRO = 11, LOOP = 8, BLEND = 1.2, FPS = 30, W = 716, H = 966, JOBS = 4;
const ids = (process.argv[2] || 'snow,rain,mint,onyx,city,dawn,sea,forest').split(','), total = Math.round((INTRO + LOOP + BLEND) * FPS);
const out = path.join(__dirname, '../../static/medal-scenes'), tmp = process.env.FRAMES || fs.mkdtempSync('/tmp/medal-scenes-');
const name = (id, f) => `${tmp}/${id}/${String(f).padStart(4, '0')}.png`;
function paint(o) { // 在頁面裡執行
  const { t, T0, T1, X0, X1 } = o, clamp = v => Math.max(0, Math.min(1, v)), io = v => (v = clamp(v), v * v * (3 - 2 * v)), TB = T1 + .42;
  const p = clamp((t - T0) / (T1 - T0)), hx = t > T0 ? X0 + (X1 - X0) * (.45 * p + .55 * io(p)) : -.2;
  draw({ T: t + 20, HX: hx + clamp((t - T1) / 1.6) * .42, DAY: .62 * io((t - T0 - .5) / (T1 - T0)) + .38 * io((t - TB) / 1.5), BURST: t > TB ? Math.exp(-(t - TB) * 1.05) * clamp((t - TB) * 14) : 0,
    PUSH: io((t - .4) / 6.4), SN: Math.max(0, t - TB), GA: t < TB ? Math.pow(io((t - T1 + .25) / .62), 1.3) : Math.exp(-(t - TB) * 16) });
}
const jobs = [];
for (const id of ids) { fs.mkdirSync(`${tmp}/${id}`, { recursive: true }); for (let f = 0; f < total; f++) if (!fs.existsSync(name(id, f))) jobs.push([id, f]); }
const all = jobs.length;
async function worker() {
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: W, height: H } }); let now = '';
  while (jobs.length) {
    const [id, f] = jobs.shift();
    if (id !== now) {
      now = id; await p.goto('about:blank'); await p.setContent(`<body style="margin:0"><canvas id="v" width="${W}" height="${H}" style="display:block"></canvas>`);
      for (const file of ['head.js', id + '.js']) await p.addScriptTag({ path: path.join(__dirname, file) });
      await p.evaluate(id => { window.SS = 1.25; window.draw = rewardScene(document.getElementById('v'), id); }, id);
    }
    await p.evaluate(paint, { t: f / FPS, T0, T1, X0, X1 });
    await p.screenshot({ path: name(id, f) + '.tmp', type: 'png' }); fs.renameSync(name(id, f) + '.tmp', name(id, f));
    if (jobs.length % 100 === 0) console.log(`${all - jobs.length}/${all}`);
  }
  await b.close();
}
const ff = a => new Promise((ok, no) => execFile('ffmpeg', ['-loglevel', 'error', '-y', ...a], e => e ? no(e) : ok()));
const enc = ['-c:v', 'libx264', '-preset', 'slow', '-profile:v', 'high', '-crf', '27', '-maxrate', '1900k', '-bufsize', '3800k', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-g', '60', '-an', '-movflags', '+faststart'];
const color = 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p';
async function encode(id) {
  const seq = ['-framerate', String(FPS), '-i', `${tmp}/${id}/%04d.png`], a = INTRO, z = INTRO + LOOP;
  // 開場播到 INTRO + BLEND，正好接上循環段的第一格；循環段最後 BLEND 秒疊回開頭，接縫看不出來。
  await ff([...seq, '-vf', color, '-frames:v', String(Math.round((INTRO + BLEND) * FPS)), ...enc, `${out}/${id}-intro.mp4`]);
  await ff([...seq, '-filter_complex', `[0]split[p][q];[p]trim=${a + BLEND}:${z + BLEND},setpts=PTS-STARTPTS[m];[q]trim=${a}:${a + BLEND},setpts=PTS-STARTPTS[h];[m][h]xfade=transition=fade:duration=${BLEND}:offset=${LOOP - BLEND},${color}[v]`, '-map', '[v]', ...enc, `${out}/${id}-loop.mp4`]);
  await ff(['-i', name(id, Math.round((a + BLEND) * FPS)), '-c:v', 'libwebp', '-quality', '80', `${out}/${id}-day.webp`]);
  await ff(['-i', name(id, 0), '-c:v', 'libwebp', '-quality', '80', `${out}/${id}-night.webp`]);
}
(async () => {
  await Promise.all([...Array(JOBS)].map(worker));
  for (const id of ids) await encode(id);
  if (!process.env.FRAMES) fs.rmSync(tmp, { recursive: true });
  console.log('done');
})().catch(e => { console.error(e); process.exit(1); });
