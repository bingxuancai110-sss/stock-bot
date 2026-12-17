"""Run with Playwright. No live accounts or external requests."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

repo = Path(__file__).resolve().parents[2]
with sync_playwright() as p:
    browser = p.chromium.launch(channel=os.getenv("BROWSER_CHANNEL") or None)
    for width in (375, 390, 430, 1280):
        page = browser.new_page(viewport={"width": width, "height": 812},
                                reduced_motion="reduce" if width == 375 else "no-preference")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_content("""<html data-ui-theme="night"><body id="stockbot-app">
          <header class="app-header" style="position:sticky;top:0;height:60px"><h1>持股</h1></header>
          <main id="app-page-content"><h2>總覽</h2><div style="height:1000px"></div>
          <details><summary>詳細</summary><h2>收合內容</h2></details>
          <h2>持股明細</h2><div style="height:1200px"></div></main></body></html>""")
        page.add_style_tag(path=repo / 'static/app-experience.css')
        page.add_script_tag(path=repo / 'static/app-experience.js')
        trigger = page.locator('.sb-outline-trigger')
        if width == 1280:
            assert not trigger.count()
        else:
            trigger.click()
            sheet = page.locator('dialog.sb-sections')
            assert sheet.is_visible()
            assert sheet.bounding_box()['width'] <= width
            assert page.locator('.sb-sheet-list button').all_text_contents() == ['回到頂端','總覽','持股明細']
            touch = page.context.new_cdp_session(page)
            def swipe(distance):
                page.wait_for_timeout(270)
                box = page.locator('.sb-sheet-head').bounding_box()
                x, y = width // 2, box['y'] + 14
                def send(kind, offset):
                    points = [] if kind == 'touchEnd' else [{'x': x, 'y': y + offset}]
                    touch.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': points})
                send('touchStart', 0)
                for step in range(1, 6):
                    send('touchMove', distance * step / 5)
                send('touchEnd', distance)
                page.wait_for_timeout(300)
            swipe(25)
            assert sheet.is_visible() and page.evaluate('scrollY') == 0
            swipe(130)
            assert not sheet.is_visible()
            assert trigger.get_attribute('aria-expanded') == 'false'
            trigger.click()
            page.keyboard.press("Escape")
            assert not sheet.is_visible()
            trigger.click()
            page.locator('.sb-sheet-list button').last.click()
            page.wait_for_function('scrollY > 950')
            page.wait_for_timeout(750)
            assert 60 <= page.locator('h2').last.bounding_box()['y'] <= 100
            trigger.click()
            assert '第 2 / 2 段' in page.locator('.sb-sheet-count').inner_text()
            page.locator('.sb-sheet-list button').first.click()
            page.wait_for_function('scrollY === 0')
            page.evaluate("""document.dispatchEvent(new Event('stockbot:pageleaving'));
              document.querySelector('main').innerHTML='<h2>單一段落</h2>';
              document.dispatchEvent(new Event('stockbot:pagecontentready'))""")
            assert trigger.is_visible()
            trigger.click()
            assert page.locator('#sb-sections-title').inner_text() == '快速前往'
            page.keyboard.press('Escape')
            page.evaluate('''document.querySelector('main').innerHTML =
              Array.from({length:8},(_,i)=>'<h2>研究'+i+'</h2>').join('')''')
            trigger.click()
            search = page.locator('.sb-sheet-search')
            search.fill('研究6')
            assert page.locator('.sb-sheet-list button:visible').all_text_contents() == ['研究6']
            search.fill('沒有')
            assert page.locator('.sb-sheet-list button:visible').count() == 0
            search.fill('')
            assert page.locator('.sb-sheet-list button:visible').count() == 9
        assert not errors, errors
        print(width, 'passed')
        page.close()
    browser.close()
