"""Run against the isolated home renderer fixture, never a signed-in account."""
from pathlib import Path
from urllib.parse import urlparse
import os
from playwright.sync_api import sync_playwright

repo = Path(__file__).resolve().parents[2]
root = Path(os.environ['STOCKBOT_UI_ARTIFACTS'])
with sync_playwright() as p:
    browser = p.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL"))
    page = browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
    def route(r):
        u = urlparse(r.request.url).path
        if u.startswith('/static/') and (repo/u[1:]).is_file():
            r.fulfill(path=repo/u[1:])
        elif u == '/web/portfolio':
            r.fulfill(path=root/'home.html')
        else:
            r.fulfill(json={'ok':True,'market_open':False,'updates':[]})
    page.route('**/*',route)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_default_timeout(3000)
    page.goto('https://fixture.test/web/portfolio')
    for width in [375,390,430,1280]:
        page.set_viewport_size({'width':width,'height':844})
        page.wait_for_timeout(250)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
        print(width,'layout passed')
    page.set_viewport_size({'width':390,'height':844})
    split = page.locator('[data-impact-split]')
    split.evaluate("""el=>{el.dataset.counts='8,3';document.getElementById('hv2').dispatchEvent(new Event('home:contributionsupdated'))}""")
    assert page.locator('[data-impact-count=positive]').inner_text() == '拉抬 8 檔'
    page.locator('.home-impact-section').screenshot(path=root/'impact.png')
    for side in ('positive','negative'):
        page.locator('[data-home-contribution-rows='+side+'] [data-home-chart-row]').first.click()
        assert page.locator('[data-home-contribution-rows='+side+'] [data-hv2-chart-detail]').first.is_visible()
    row = page.locator('[data-home-chart-row]').first
    row.tap()
    row.tap()
    assert row.evaluate("el=>getComputedStyle(el).outlineStyle") == 'none'
    detail = row.locator('[data-hv2-chart-detail]')
    detail.evaluate("""el=>{
        el.textContent='個股漲跌 +6.23%・佔你的組合 19.8%；行情 2026-12-17 13:30:00'
        document.getElementById('hv2').dispatchEvent(new Event('home:contributionsupdated'))
    }""")
    assert detail.locator('.impact-fact').count()==3
    assert detail.evaluate('el=>el.scrollWidth<=el.clientWidth')
    row.screenshot(path=root/'detail.png')
    row.focus()
    page.keyboard.press('Tab')
    page.keyboard.press('Shift+Tab')
    assert row.evaluate("el=>el.matches(':focus-visible') && getComputedStyle(el).outlineStyle==='solid'")
    search = page.locator('[data-hold-search]')
    cards=page.locator('.hv2-hold:visible')
    search.fill('1007')
    assert cards.count()==1 and cards.first.get_attribute('data-code')=='1007'
    clear=page.locator('[data-hold-clear]')
    for query in ('１００７、00981a','1007 00981A','1007，00981A,1007'):
        search.fill(query)
        assert cards.count()==2
    assert clear.bounding_box()['height']>=44
    clear.tap()
    assert cards.count()==5 and clear.is_hidden() and search.input_value()==''
    search.fill('不存在')
    assert cards.count()==0
    search.fill('')
    assert cards.count()==5
    search.fill('台股')
    assert cards.count()==1
    search.fill('臺股')
    assert cards.count()==1
    search.fill('')
    sort=page.locator('[data-hv2-sort=name]')
    sort.click()
    assert cards.first.get_attribute('data-code')=='00981A'
    sort.click()
    assert cards.first.get_attribute('data-code')=='1007'
    page.evaluate("document.documentElement.dataset.uiTheme='night'")
    page.locator('[data-hv2-holdings]').scroll_into_view_if_needed()
    page.screenshot(path=root/'holdings-night.png')
    assert not errors,errors
    print('impact, search, sort passed')
    browser.close()
