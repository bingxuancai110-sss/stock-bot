// 重做勳章圖：node scripts/medals_art/build.js [id ...]
const fs = require('fs'), path = require('path'), {chromium} = require('playwright');
const art = require('./emblems.js'), out = path.join(__dirname, '../../static/medals');
(async () => {
  const b = await chromium.launch({args: ['--allow-file-access-from-files']}), p = await b.newPage();
  p.on('console', m => console.log(m.text())); p.on('pageerror', e => console.log(e.message));
  await p.goto('file://' + path.join(__dirname, 'bake.html'));
  for (const id of process.argv.length > 2 ? process.argv.slice(2) : Object.keys(art)) {
    const r = await p.evaluate(([e, n]) => make(e, n), [art[id], 288]);
    for (const [k, name] of [['map', id + '-3d'], ['on', id], ['off', id + '-off']]) fs.writeFileSync(path.join(out, name + '.webp'), Buffer.from(r[k], 'base64'));
  }
  await b.close();
})();
