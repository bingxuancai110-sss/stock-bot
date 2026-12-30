/* 勳章頁獎勵列的八張小圖：從 static/medal-scenes/ 的靜態圖各裁一塊，拼成 static/medals/rewards.webp。用法：node scripts/medals_art/swatches.js */
const path = require('path'), { execFileSync } = require('child_process');
const root = path.resolve(__dirname, '../../static');
// 每張圖裁哪一塊 (左、上、邊長)，挑看得出主角的地方。
const CROP = { forest: [250, 250, 440], onyx: [120, 330, 520], city: [270, 170, 420], snow: [130, 200, 520], dawn: [160, 260, 460], sea: [190, 330, 460], rain: [250, 180, 466], mint: [130, 230, 520] };
const ids = Object.keys(CROP), cut = ids.map((id, i) => `[${i}]crop=${CROP[id][2]}:${CROP[id][2]}:${CROP[id][0]}:${CROP[id][1]},scale=144:144[c${i}]`).join(';');
execFileSync('ffmpeg', ['-loglevel', 'error', '-y', ...ids.flatMap(id => ['-i', path.join(root, `medal-scenes/${id}-day.webp`)]), '-filter_complex', `${cut};${ids.map((_, i) => `[c${i}]`).join('')}hstack=8`, '-c:v', 'libwebp', '-quality', '86', path.join(root, 'medals/rewards.webp')], { stdio: 'inherit' });
