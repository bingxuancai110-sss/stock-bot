/* 勳章頁獎勵列的八張小圖：把 static/medal-fx.js 的背景各畫一格，拼成 static/medals/rewards.webp。用法：node scripts/medals_art/swatches.js */
const path = require('path'), fs = require('fs'), { chromium } = require('playwright');
const root = path.resolve(__dirname, '../..');
(async () => {
  const browser = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] }), page = await browser.newPage();
  await page.addScriptTag({ path: path.join(root, 'static/medal-fx.js') });
  const data = await page.evaluate(() => {
    const out = document.createElement('canvas'), pen = out.getContext('2d'); out.width = 1152; out.height = 144;
    ['forest', 'onyx', 'city', 'snow', 'dawn', 'sea', 'rain', 'mint'].forEach((id, i) => {
      const c = document.createElement('canvas'); c.width = 520; c.height = 440;
      Skins.skin(c, id)(14); pen.drawImage(c, 40, 0, 440, 440, i * 144, 0, 144, 144); Skins.free(c);
    });
    return out.toDataURL('image/webp', .86);
  });
  fs.writeFileSync(path.join(root, 'static/medals/rewards.webp'), Buffer.from(data.split(',')[1], 'base64'));
  await browser.close();
})();
