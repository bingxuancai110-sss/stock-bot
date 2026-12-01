"""Capture the actual staging renderer over a local fixture, using verified exchange data."""
from pathlib import Path
import sys
from urllib.parse import parse_qsl, urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from industry_map import Catalogue, catalogue_source
from industry_map_store import bundled_seed
from industry_map_ui import render, tag_links

OUT = ROOT / "test-artifacts" / "industry-map"
OUT.mkdir(parents=True, exist_ok=True)
seed = bundled_seed()
catalogue = Catalogue(catalogue_source(), seed["roster"])
home = "http://industry-preview.test/web/industry-map"
stock_group = next(key for key, name, status in catalogue.stock_tags["2308"]
                   if status != "watch_unverified")
header = '''<style>html{background:#edf1f3;font-family:system-ui,sans-serif}
body{margin:0;color:#203642;}main{margin:auto;max-width:930px;padding:58px 10px 78px}
.preview-header{position:fixed;top:0;left:0;right:0;padding:14px;background:#fffffff4;border-bottom:1px solid #dce4e8;z-index:2;font-weight:850}
.preview-nav{position:fixed;bottom:10px;left:50%;transform:translateX(-50%);
width:calc(100% - 20px);max-width:650px;z-index:2;padding:12px 4px;border-radius:18px;
border:1px solid #dce4e8;background:#fff;display:grid;grid-template-columns:repeat(7,1fr);text-align:center;font-size:10px;}
.preview-nav b{color:#244957}</style><script defer src="/static/industry-map.js"></script>'''


def handle(route):
    parts = urlsplit(route.request.url)
    if parts.path.startswith("/static/"):
        file = ROOT / "static" / parts.path.split("/")[-1]
        route.fulfill(path=file, content_type="text/css" if file.suffix == ".css" else "text/javascript")
        return
    args = dict(parse_qsl(parts.query))
    if parts.path == "/web/positions":
        route.fulfill(content_type="text/html; charset=utf-8", body=(
            '<meta name=viewport content="width=device-width, initial-scale=1">'
            '<link rel="stylesheet" href="/static/portfolio-v2.css">'
            '<div id="stockbot-app"><div id="stockbot-shell"><div id="app-page-content">'
            '<div id="portfolio-v2"><h2>奇鋐 3017</h2>'
            + tag_links(catalogue, "3017", compact=True) + '</div></div></div></div>'))
        return
    body = render(catalogue, seed["days"], {}, args, expected="2026-11-30",
                  updated="11/30 官方收盤", roster_confirmed=True)
    route.fulfill(content_type="text/html; charset=utf-8", body=(
        "<!doctype html><html lang=zh-Hant><meta name=viewport content='width=device-width, initial-scale=1'>"
        + header + "<div class=preview-header>台股 BOT · 產業地圖</div><main>" + body
        + '</main><nav class="preview-nav"><span>今日</span><span>看盤</span><span>持股</span><span>選股</span>'
          "<span>排行榜</span><b>產業地圖</b><span>更多</span></nav></html>"))


with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    page = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("http://industry-preview.test/**", handle)
    page.goto(home)
    page.locator(".im-tile").first.wait_for()
    assert page.locator(".im-tile.up,.im-tile.down").count()
    assert page.locator(".im-tile").count() <= 12
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=OUT / "industry-map-mobile.png", full_page=True)
    jump = page.get_by_role("link", name="輪動圖")
    jump.click()
    assert jump.get_attribute("aria-current") == "location"
    assert page.locator("#im-rotation h2").evaluate("(el) => el === document.activeElement")
    rotation = page.locator("[data-im-rotation]").first
    chip = rotation.locator("button[data-im-pick]").first
    chip.click()
    assert chip.get_attribute("aria-pressed") == "true"
    assert rotation.locator(".im-rotation-group.is-active").count() == 1
    assert rotation.locator("[data-im-reading]:visible").count() == 1
    rotation.screenshot(path=OUT / "industry-map-rotation.png")
    chip.click()
    assert chip.get_attribute("aria-pressed") == "false"
    page.goto(home + "?group=" + stock_group + "&focus=2308")
    source = page.locator("#im-source-2308")
    assert source.locator(".im-source-badge").inner_text() == "來源股票"
    page.locator(".im-source-jump").click()
    assert source.locator("a").evaluate("(element) => element === document.activeElement")
    chart = page.locator("[data-im-history]").first
    slider = chart.get_by_role("slider")
    assert slider.get_attribute("aria-valuetext") == "2026-11-30"
    slider.press("Home")
    assert slider.get_attribute("aria-valuetext") == "2026-11-23"
    assert chart.locator("[data-im-history-value]:visible").count() == 1
    chart.screenshot(path=OUT / "industry-map-performance.png")
    page.get_by_role("button", name="收藏").click()
    assert page.get_by_role("button", name="已收藏").get_attribute("aria-pressed") == "true"
    page.screenshot(path=OUT / "industry-map-detail.png", full_page=True)
    page.goto(home + "?kind=concept&q=2308")
    assert page.locator("[data-im-favorites] a:visible").count() == 1
    assert page.locator(".im-tile").count() > 0
    page.locator("select[name=days]").select_option("60")
    page.get_by_role("button", name="套用").click()
    page.wait_for_url("**days=60**")
    assert page.locator(".im-tile").first.locator("strong").inner_text() == "—"
    page.goto(home + "?days=1&kind=industry&sort=relative")
    rotation = page.locator("[data-im-rotation]").first
    assert not rotation.evaluate("(el) => el.closest('.im-section').classList.contains('im-reveal')")
    rotation.scroll_into_view_if_needed()
    page.wait_for_function("document.querySelector('[data-im-rotation]').closest('.im-section').classList.contains('im-reveal')")
    rotation.locator("button[data-im-pick]").first.click()
    selected = rotation.locator("button[aria-pressed=true]").first.inner_text()
    detail = rotation.locator("[data-im-reading]:visible a")
    detail.scroll_into_view_if_needed()
    y = page.evaluate("window.scrollY")
    assert y > 0
    detail.click()
    page.get_by_role("link", name="返回熱力圖").click()
    page.wait_for_function("(y) => Math.abs(scrollY - y) < 20", arg=y)
    assert page.locator("select[name=sort]").input_value() == "relative"
    assert page.locator("[data-im-rotation] button[aria-pressed=true]").first.inner_text() == selected
    page.emulate_media(reduced_motion="reduce")
    page.goto(home + "?sort=turnover")
    page.locator(".im-rank").scroll_into_view_if_needed()
    assert page.locator(".im-reveal").count() == 0
    page.goto("http://industry-preview.test/web/positions")
    assert page.locator(".p2-concept-tags > a:visible").count() == 1
    assert not page.get_by_text("未納入族群統計", exact=False).is_visible()
    page.locator(".p2-concept-more summary").click()
    assert page.get_by_text("未納入族群統計", exact=False).is_visible()
    assert page.locator(".p2-concept-watch a:visible").count() > 0
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    browser.close()
print(OUT)
