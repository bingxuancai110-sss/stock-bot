"""Home-screen app shell: service worker, offline page, icons and iPhone splash screens."""
import gzip
import json
import os
import re
from pathlib import Path

from flask import Flask, jsonify, make_response

from tests.main_function_loader import source
from main_function_loader import source as main_source
from shell_assets import link_shell_blocks, shell_asset, static_hash, static_manifest
from static_pages import WEB_OFFLINE_HTML

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"


def _block(start, end_pattern):
    src = source()
    i = src.index(start)
    m = re.compile(end_pattern, re.M).search(src, i + len(start))
    return src[i:m.start()]


def _ns():
    ns = {"jsonify": jsonify, "make_response": make_response,
          "os": os, "static_manifest": static_manifest}
    exec(_block("_IOS_SPLASH_SIZES = [", r"^def render_page\("), ns)
    ns["WEB_OFFLINE_HTML"] = WEB_OFFLINE_HTML
    for name in ("web_pwa_manifest", "web_service_worker", "web_offline_page"):
        m = re.search(r"(?ms)^def " + name + r"\b.*?(?=^@app|^def |^[A-Z_]+ = )", source())
        exec(m[0], ns)
    return ns


def _client(ns):
    app = Flask(__name__, static_folder=str(STATIC))
    ns["app"] = app
    app.add_url_rule("/web/manifest.json", view_func=ns["web_pwa_manifest"])
    app.add_url_rule("/web/sw.js", view_func=ns["web_service_worker"])
    app.add_url_rule("/web/offline", view_func=ns["web_offline_page"])
    return app.test_client()


def test_manifest_icons_and_shortcuts_point_to_real_files():
    client = _client(_ns())
    manifest = client.get("/web/manifest.json").get_json()
    assert manifest["scope"] == "/web/" and manifest["display"] == "standalone"
    purposes = {i["purpose"] for i in manifest["icons"]}
    assert {"any", "maskable"} <= purposes
    sizes = {i["sizes"] for i in manifest["icons"] if i["type"] == "image/png"}
    assert {"192x192", "512x512"} <= sizes
    for icon in manifest["icons"]:
        if icon["src"].startswith("/static/"):
            assert (STATIC / icon["src"][len("/static/"):].split("?")[0]).is_file(), icon["src"]
    assert [s["url"] for s in manifest["shortcuts"]] == ["/web/positions", "/web/workbench", "/web/active-etf"]


def test_every_ios_splash_link_has_its_image():
    ns = _ns()
    links = ns["IOS_SPLASH_LINKS"]
    hrefs = re.findall(r'href="/static/(splash/[^"]+)"', links)
    assert len(hrefs) == len(ns["_IOS_SPLASH_SIZES"]) == 9
    for href in hrefs:
        assert (STATIC / href).is_file(), href
    assert "{IOS_SPLASH_LINKS}" in source()


def test_service_worker_served_under_web_scope_without_caching():
    client = _client(_ns())
    resp = client.get("/web/sw.js")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("application/javascript")
    assert resp.headers["Cache-Control"] == "no-cache"
    assert resp.headers["Service-Worker-Allowed"] == "/web/"


def test_offline_page_has_no_user_data_and_retries():
    client = _client(_ns())
    html = client.get("/web/offline").get_data(as_text=True)
    assert "目前沒有網路連線" in html and "addEventListener('online'" in html
    assert "stockbot_token" not in html


def test_service_worker_never_caches_pages():
    sw = (STATIC / "sw.js").read_text(encoding="utf-8")
    # Only /static/ responses are written to the cache; pages fall back to the offline page.
    assert sw.count("cache.put(") == 1
    assert "cacheFirst" in sw and "indexOf('/static/') === 0" in sw and "indexOf('/assets/') === 0" in sw
    assert "request.mode === 'navigate'" in sw and "networkWithOfflineFallback" in sw
    assert "request.method !== 'GET'" in sw


def test_service_worker_knows_every_stylesheet_and_script():
    """手機上的檔案靠內容代碼判斷要不要重抓，忘了改版本號也不會一直看到舊的。"""
    sent = _client(_ns()).get("/web/sw.js").get_data(as_text=True)
    table = json.loads(re.search(r"var ASSETS = (\{.*?\});", sent)[1])
    assert table == json.loads(static_manifest())
    assert table["redesign.css"] == static_hash("redesign.css") and len(table) > 60
    assert static_hash("../main.py") is None and static_hash("app-icon-192.png") is None
    # 影片要能分段讀，不可以從快取整包回。
    worker = (STATIC / "sw.js").read_text(encoding="utf-8")
    assert worker.index("MEDIA.test(url.pathname)") < worker.index("event.respondWith(cacheFirst")


def test_shared_styles_and_script_leave_the_page_but_keep_their_order():
    page = ('<head><!--shell:css:demo--><style id="a">a{}</style>\n<style>b{}</style><!--/shell--><style>c{}</style></head>'
            '<body><!--shell:js:demo--><script>go()</script><!--/shell--><p>x</p></body>')
    out = link_shell_blocks(page)
    links = re.findall(r'(?:href|src)="/assets/(shell-demo\.(?:css|js))\?v=(\w+)"', out)
    assert [name for name, _ in links] == ["shell-demo.css", "shell-demo.js"]
    assert "a{}" not in out and "go()" not in out and "<style>c{}</style>" in out and "<p>x</p>" in out
    version, packed, kind = shell_asset("demo.css")
    assert version == links[0][1] and kind.startswith("text/css")
    assert gzip.decompress(packed).decode().split() == ["a{}", "b{}"]
    assert link_shell_blocks("<p>沒有圈起來</p>") == "<p>沒有圈起來</p>"
    assert link_shell_blocks(page.replace("b{}", "b{x}")) != out


def test_first_content_request_starts_before_the_stylesheets():
    src = source()
    assert "'<meta charset=\"UTF-8\">\\n' + _EARLY_FETCH % staged_literal" in src
    # 兩邊組網址的順序要一樣，載入畫面才接得到同一份，不會要兩次。
    assert "q.set('fragment','1');if(%s)q.set('fast','1')" in src
    assert "first && first.url === url ? first.request" in src


def test_whole_page_styles_use_flags_instead_of_has():
    """「整頁有沒有某東西」寫成 :has() 會讓動畫每一格都重算整頁，持股頁因此掉格。"""
    rule = re.compile(r"(?:#stockbot-shell|#app-page-content|\.app-page-content|\.rows):has\(([^{]*)")
    allowed = ("#loading.market-loading-screen", "#rankTabs")
    for name in [*STATIC.glob("*.css"), *ROOT.glob("*.py")]:
        for found in rule.findall(name.read_text(encoding="utf-8-sig")):
            assert found.startswith(allowed), (name.name, found[:80])
    flags = (STATIC / "page-flags.js").read_text(encoding="utf-8")
    used = set(re.findall(r'data-sb-has~="([\w-]+)"', source() + "".join(
        p.read_text(encoding="utf-8") for p in STATIC.glob("*.css")) + (ROOT / "notification_center.py").read_text(encoding="utf-8")))
    assert used and all(f"'{n}'" in flags or f"{n}:" in flags for n in used), used


def test_pages_register_the_service_worker():
    assert "navigator.serviceWorker.register('/web/sw.js', {{scope: '/web/'}})" in source()


def test_push_receipt_follows_the_notification():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    worker = (root / "static" / "sw.js").read_text(encoding="utf-8")
    push = worker[worker.index("addEventListener('push'"):worker.index("addEventListener('notificationclick'")]
    assert push.index("showNotification") < push.index("receipt(data.tag, true)")
    assert '"/web/api/push/receipt"' in main_source()
