"""不用登入的頁面：介紹、隱私、條款、示範、安裝檔。"""
import demo_mode
from flask import g as flask_g, jsonify, make_response, redirect, request, send_from_directory
from page_shell import UI_BUILD
from static_pages import WEB_OFFLINE_HTML
from user_accounts import _revoke_web_token, current_web_user
from web_app import app
from welcome_pages import render_about_page, render_not_found_page, render_privacy_page, render_terms_page



@app.after_request
def _demo_banner(response):
    """晚註冊的 after_request 先執行，所以這裡拿到的是壓縮前的 HTML。"""
    if (request.path.startswith("/web") and getattr(flask_g, "web_uid", None) == demo_mode.UID
            and response.mimetype == "text/html" and not response.direct_passthrough):
        response.set_data(demo_mode.add_banner(response.get_data(as_text=True)))
    return response

# --- 首頁與健康檢查 ---
@app.route("/about", methods=["GET"])
def public_product_landing():
    """Public shareable product introduction; contains no user-specific data."""
    response = make_response(render_about_page())
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=600"
    response.headers["X-Robots-Tag"] = "index, follow"
    response.headers["X-StockBot-UI-Version"] = UI_BUILD
    return response


@app.route("/privacy", methods=["GET"])
def public_privacy_page():
    """公開的隱私說明，不含任何使用者資料。"""
    return make_response(render_privacy_page())


@app.route("/terms", methods=["GET"])
def public_terms_page():
    return make_response(render_terms_page())


@app.route("/demo", methods=["GET"])
def start_demo():
    """先逛逛：給一個短期 Cookie，用示範持股看真正的頁面；已登入的人直接回自己的首頁。"""
    response = redirect("/web/portfolio")
    if not current_web_user():
        response.set_cookie(demo_mode.COOKIE, "1", max_age=demo_mode.HOURS * 3600, path="/",
                            httponly=True, samesite="Lax", secure=True)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@app.route("/demo/exit", methods=["GET"])
def end_demo():
    response = redirect("/auth/choose")
    response.delete_cookie(demo_mode.COOKIE, path="/")
    response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(404)
def friendly_not_found(error):
    """人打開的網址找不到時給中文頁和返回連結；程式呼叫維持原本的回應。"""
    if request.method != "GET" or request.path.startswith("/web/api") \
            or "text/html" not in request.headers.get("Accept", ""):
        return error
    return render_not_found_page(), 404


@app.route("/", methods=["GET"])
def home():
    # 已登入者直接回到個人首頁；未登入者才進入 Google 註冊／登入入口。
    # 登入狀態只放在 HttpOnly cookie，不再把權杖帶進網址。
    uid = current_web_user()
    if uid:
        target = "/web/portfolio"
    else:
        target = "/auth/choose?ui=v11-botanical-editorial"
    response = redirect(target)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-StockBot-UI-Version"] = UI_BUILD
    return response


@app.route("/auth/logout", methods=["GET", "POST"])
def auth_logout():
    """只清除目前瀏覽器的登入憑證，不刪除 BOT 帳號或任何投資資料。"""
    _revoke_web_token(request.cookies.get("stockbot_token"))
    response = redirect("/auth/choose?logged_out=1", code=303 if request.method == "POST" else 302)
    response.delete_cookie("stockbot_token", path="/")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


@app.route("/health", methods=["GET"])
def health_check():
    return "Bot is alive and awake!", 200


@app.route("/ui-version", methods=["GET"])
def ui_version_check():
    """公開的介面版本檢查，只回傳版本與測試路徑，不包含任何帳號資料。"""
    response = make_response(jsonify({
        "ui_version": UI_BUILD,
        "login_entry": "/auth/choose",
        "welcome_page": "/web/portfolio",
        "leaderboard_page": "/web/leaderboard",
    }), 200)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-StockBot-UI-Version"] = UI_BUILD
    return response


@app.route('/web/manifest.json')
def web_pwa_manifest():
    # iPhone 啟動畫面在 IOS_SPLASH_LINKS；Android 用這裡的 background_color 與圖示。
    return jsonify({
        "id": "/web/portfolio",
        "name": "台股 BOT",
        "short_name": "台股 BOT",
        "lang": "zh-Hant-TW",
        "start_url": "/web/portfolio",
        "scope": "/web/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#F4F7FA",
        "theme_color": "#315E9B",
        "description": "台股投資、持股、盤前、選股與行事曆工具",
        "categories": ["finance"],
        "icons": [
            {"src": "/static/app-icon-192.png?v=3", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/static/app-icon-512.png?v=3", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/static/app-icon-maskable-512.png?v=3", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
            {"src": "/web/app-icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
        ],
        # 長按主畫面圖示的快捷入口（Android／桌面 Chrome 支援；iPhone 目前不顯示）。
        "shortcuts": [
            {"name": "持股", "short_name": "持股", "url": "/web/positions",
             "icons": [{"src": "/static/app-icon-192.png?v=3", "sizes": "192x192", "type": "image/png"}]},
            {"name": "選股工作台", "short_name": "選股", "url": "/web/workbench",
             "icons": [{"src": "/static/app-icon-192.png?v=3", "sizes": "192x192", "type": "image/png"}]},
            {"name": "主動式 ETF", "short_name": "主動ETF", "url": "/web/active-etf",
             "icons": [{"src": "/static/app-icon-192.png?v=3", "sizes": "192x192", "type": "image/png"}]},
        ],
    })


@app.route('/web/sw.js')
def web_service_worker():
    """Service Worker 必須從 /web/ 底下提供，才能管理整個 /web/ 範圍。"""
    resp = send_from_directory(app.static_folder, 'sw.js', max_age=0)
    resp.headers['Content-Type'] = 'application/javascript; charset=utf-8'
    resp.headers['Cache-Control'] = 'no-cache'
    resp.headers['Service-Worker-Allowed'] = '/web/'
    return resp


@app.route('/web/offline')
def web_offline_page():
    """Service Worker 安裝時快取這頁；不含任何使用者資料，所以可以快取。"""
    resp = make_response(WEB_OFFLINE_HTML)
    resp.headers['Content-Type'] = 'text/html; charset=utf-8'
    return resp


@app.route('/web/app-icon.svg')
def web_pwa_icon():
    svg="""<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1024 1024'><defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='#4C82C6'/><stop offset='1' stop-color='#27528C'/></linearGradient></defs><rect width='1024' height='1024' rx='224' fill='url(#g)'/><rect x='212' y='262' width='600' height='500' rx='112' fill='#fff'/><path d='M308 626L436 494L532 564L716 366' fill='none' stroke='#E23A2E' stroke-width='66' stroke-linecap='round' stroke-linejoin='round'/></svg>"""
    resp = make_response(svg)
    resp.headers['Content-Type'] = 'image/svg+xml'
    return resp
