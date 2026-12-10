const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const pw = require(process.env.STOCKBOT_PLAYWRIGHT_PACKAGE || 'playwright');
const repo = path.resolve(__dirname, '../..');
const fixtures = process.env.STOCKBOT_UI_ARTIFACTS;
const engine = process.argv[2] || 'webkit';

async function main() {
  const browser = await pw[engine].launch();
  try {
    for (const width of [320, 360, 390, 430, 768, 1280]) {
      const profile = width < 768 ? pw.devices['iPhone 13'] : {};
      const page = await browser.newPage({...profile, viewport: {width, height: 844}});
      page.setDefaultTimeout(8000);
      const errors = [], requested = [];
      let release, hold = false, fail = width === 430;
      page.on('pageerror', error => errors.push(error.message));
      await page.route('https://fixture.test/**', async route => {
        const url = new URL(route.request().url());
        if (url.pathname.startsWith('/static/')) {
          const file = path.join(repo, url.pathname.slice(1));
          return fs.existsSync(file) ? route.fulfill({path:file}) : route.fulfill({status:404});
        }
        if (url.pathname === '/web/quote-lab/app-config' || url.pathname.startsWith('/web/api/')) {
          return route.fulfill({json: {ok:false, available:false}});
        }
        const entry = {'/web/portfolio':'home','/web/positions':'positions','/web/active-etf':url.searchParams.has('code')?'detail':'etf'}[url.pathname];
        if (!entry || route.request().headers()['x-stockbot-preload'] === '1') return route.fulfill({status:404});
        const fragment = url.searchParams.has('fragment');
        if (fragment) {
          requested.push(entry);
          if (fail && entry === 'etf') return route.fulfill({status:503});
          if (hold && entry === 'etf') {
            await new Promise(resolve => { release = resolve; });
          }
        }
        return route.fulfill({path:path.join(fixtures, entry + (fragment ? '-fragment' : '') + '.html')});
      });
      await page.goto('https://fixture.test/web/positions');
      await page.waitForFunction(() => window.StockBotEtfNav);
      const mobile = width < 768;
      const mainGroup = page.locator('[data-etf-nav-group="main"]');
      const etfGroup = page.locator('[data-etf-nav-group="etf"]');
      assert.equal(await mainGroup.locator('a').count(), 8);
      assert.equal(await etfGroup.getAttribute('inert'), '');
      const entry = mobile ? mainGroup.locator('[data-app-nav-key=active_etf]')
        : page.locator('.top-nav [data-app-nav-key=active_etf]');
      if (!await entry.isVisible()) {
        await page.goto('https://fixture.test/web/active-etf?code=00981A');
        assert.equal(await etfGroup.getAttribute('hidden'), null);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        console.log(engine, width, 'direct route passed; shell tabs hidden at this width');
        await page.close();
        continue;
      }
      if (width === 360) await page.emulateMedia({reducedMotion:'reduce'});
      hold = width === 390;
      const started = Date.now();
      await entry.click();
      if (width === 320) await entry.dispatchEvent('click');
      if (fail) {
        await page.waitForFunction(() => document.querySelector('[data-etf-nav-group="etf"]').hidden &&
          !document.querySelector('[data-etf-nav]').hasAttribute('aria-busy') &&
          document.querySelector('#app-page-content').getAttribute('aria-busy') !== 'true');
        assert.equal(new URL(page.url()).pathname, '/web/positions');
        fail = false;
        await entry.click();
      }
      if (hold) {
        await page.waitForFunction(() => document.querySelector('[data-etf-nav]').getAttribute('aria-busy') === null);
        assert.equal(await page.locator('[data-etf-nav-group="etf"]').getAttribute('hidden'), null);
        assert.equal(new URL(page.url()).pathname, '/web/positions');
        assert.ok(Date.now() - started < 1700, 'animation lock must release before network completion');
        assert.ok(release);
        release();
        hold = false;
      }
      await page.waitForURL('**/web/active-etf');
      if (width === 320) assert.equal(requested.filter(part => part === 'etf').length, 1);
      assert.equal(await mainGroup.getAttribute('inert'), '');
      assert.equal(await etfGroup.getAttribute('hidden'), null);
      if (await etfGroup.isVisible()) {
        const targets = await etfGroup.locator('a').evaluateAll(links => links.map(a => a.getBoundingClientRect().toJSON()));
        for (const rect of targets) assert.ok(rect.width >= 44 && rect.height >= 44 && rect.left >= 0 && rect.right <= width);
      }
      if (width === 390 && process.env.STOCKBOT_ETF_CAPTURE) {
        await page.waitForFunction(() => !document.querySelector('[data-etf-nav]').hasAttribute('aria-busy'));
        await page.screenshot({path:process.env.STOCKBOT_ETF_CAPTURE});
      }
      await page.goto('https://fixture.test/web/active-etf?code=00981A');
      assert.equal(await etfGroup.getAttribute('hidden'), null);
      if (await etfGroup.isVisible()) {
        await etfGroup.getByRole('link', {name:'ETF雷達'}).click();
        await page.waitForURL('**/web/active-etf');
        await etfGroup.getByRole('link', {name:'返回'}).click();
        await page.waitForURL('**/web/positions');
        assert.equal(await etfGroup.getAttribute('inert'), '');
        await page.goBack();
        await page.waitForURL('**/web/active-etf');
        assert.equal(await etfGroup.getAttribute('hidden'), null);
      }
      if (width === 390) {
        await page.goto('https://fixture.test/web/positions');
        hold = true;
        release = null;
        await entry.click();
        await page.waitForFunction(() => !document.querySelector('[data-etf-nav]').hasAttribute('aria-busy'));
        await etfGroup.getByRole('link', {name:'返回'}).click();
        await page.waitForFunction(() => document.querySelector('[data-etf-nav-group="etf"]').hidden &&
          !document.querySelector('[data-etf-nav]').hasAttribute('aria-busy'));
        release?.();
        assert.equal(new URL(page.url()).pathname, '/web/positions');
        assert.equal(await page.locator('#app-page-content h2').textContent(), '持股');
      }
      assert.deepEqual(errors, []);
      assert.ok(requested.length < 8);
      console.log(engine, width, 'passed');
      await page.close();
    }
  } finally {
    await browser.close();
  }
}
main().catch(error => {console.error(error);process.exitCode=1;});
