"""Home-screen app shell: service worker, offline page, icons and iPhone splash screens."""
import re
from pathlib import Path

from flask import Flask, jsonify, make_response, send_from_directory

from tests.main_function_loader import source
from main_function_loader import source as main_source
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
          "send_from_directory": send_from_directory}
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
    assert "staleWhileRevalidate" in sw and "indexOf('/static/') === 0" in sw
    assert "request.mode === 'navigate'" in sw and "networkWithOfflineFallback" in sw
    assert "request.method !== 'GET'" in sw


def test_pages_register_the_service_worker():
    assert "navigator.serviceWorker.register('/web/sw.js', {{scope: '/web/'}})" in source()


def test_push_receipt_follows_the_notification():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    worker = (root / "static" / "sw.js").read_text(encoding="utf-8")
    push = worker[worker.index("addEventListener('push'"):worker.index("addEventListener('notificationclick'")]
    assert push.index("showNotification") < push.index("receipt(data.tag, true)")
    assert '"/web/api/push/receipt"' in main_source()
