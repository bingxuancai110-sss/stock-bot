"""網站本體：app、每次請求前後的處理、登入檢查。"""
import demo_mode
import gzip
import hashlib
import html
import os
import secrets
import time
from background_jobs import _background_work_memory_safe
from daily_home_context import _schedule_homepage_shared_data_refresh
from db_core import get_db_connection, release_db_connection
from flask import Flask, g as flask_g, jsonify, make_response, redirect, request
from functools import wraps
from page_shell import render_loading_shell, render_page, respond_page
from positions_store import PositionsDataUnavailable
from push_service import _CANONICAL_BASE_URL
from shell_assets import static_hash
from site_switches import _admin_feature_block, _admin_feature_enabled
from static_pages import NEED_LOGIN_HTML, RETIRED_LINK_HTML
from urllib.parse import urlencode, urlparse
from user_accounts import (
    WEB_SESSION_DAYS, _is_retired_link, _is_web_preload, _web_preload_lock, current_web_user, is_admin,
    record_activity_in_background, resolve_web_token,
)


# 在既有 bot 完成所有函式定義後呼叫 configure_daily_change_detector(...)
# 再呼叫 init_premarket_change_tables()；不要在 import 區塊直接初始化，
# 因為這個專案的資料庫 helper 定義在檔案前半段、其餘資料函式定義在後半段。
# 新增排程端點：run_in_background("盤前變化偵測", run_daily_change_detection)
# 盤前 LINE 由 build_morning_push_message() 提供短摘要與今日網頁入口。
# 完整網頁則在既有盤前頁 route 呼叫 build_today_change_web_data(user_id)。

app = Flask(__name__)


def _stockbot_background_jobs_enabled():
    """STOCKBOT_BACKGROUND_JOBS=0 keeps a second copy of the server (for example
    while moving to another Render region) from also running the timed jobs
    that start with the process. Pages and /cron endpoints still work."""
    return os.environ.get("STOCKBOT_BACKGROUND_JOBS", "1").strip() != "0"


@app.before_request
def _redirect_to_canonical_host():
    """After a host move, send old bookmarks and home-screen icons to the new host.

    Only page loads (GET/HEAD) move; POSTs such as LINE webhooks are left alone so
    nothing is lost before their settings are switched to the new address."""
    if not _CANONICAL_BASE_URL or request.method not in ("GET", "HEAD") or request.path == "/health":
        return None
    target_host = urlparse(_CANONICAL_BASE_URL).netloc
    if not target_host or request.host == target_host:
        return None
    from flask import redirect as _redirect
    query = request.query_string.decode("utf-8", "ignore")
    local_target = request.path + ("?" + query if query else "")
    target = _CANONICAL_BASE_URL + local_target
    # The login cookie belongs to the old host. Instead of putting the long-lived
    # token in the address (where access logs and history would keep it), hand the
    # new host a one-time code that expires in 60 seconds; it issues its own cookie.
    token = request.cookies.get("stockbot_token")
    if (token and "t" not in request.args and request.method == "GET"
            and (request.path == "/" or request.path.startswith("/web"))):
        user_id = resolve_web_token(token)
        code = _create_web_login_handoff(user_id) if user_id else None
        if code:
            target = (_CANONICAL_BASE_URL + "/web/session/handoff?"
                      + urlencode({"code": code, "next": local_target}))
    response = _redirect(target, 308)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response

_WEB_LOGIN_HANDOFF_SECONDS = 60


def _web_login_handoff_hash(code):
    return hashlib.sha256(str(code).encode("utf-8")).hexdigest()


def _create_web_login_handoff(user_id):
    """Store a one-time code (hashed) that the new host can trade for a session."""
    user_id = str(user_id or "").strip()
    if not user_id:
        return None
    code = secrets.token_urlsafe(24)
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO web_login_handoffs (code_hash, user_id, expires_at) "
            "VALUES (%s, %s, NOW() + make_interval(secs => %s))",
            (_web_login_handoff_hash(code), user_id, _WEB_LOGIN_HANDOFF_SECONDS),
        )
        conn.commit()
        cursor.close()
        return code
    except Exception as exc:
        print(f"⚠️ 建立換網址登入轉換碼失敗: {type(exc).__name__}", flush=True)
        try:
            if conn is not None:
                conn.rollback()
        except Exception:
            pass
        return None
    finally:
        if conn is not None:
            release_db_connection(conn)


@app.before_request
def _stockbot_start_request_timer():
    """測量每次 /web 請求的伺服器總耗時，不記錄網址 token 或個人資料。"""
    if (request.path or "").startswith("/web"):
        request.environ["stockbot_request_started_at"] = time.monotonic()


def _web_session_cookie_kwargs():
    return {"max_age": WEB_SESSION_DAYS * 86400, "path": "/", "httponly": True,
            "samesite": "Lax", "secure": True}


def _is_top_level_navigation():
    mode = request.headers.get("Sec-Fetch-Mode")
    if mode:
        return mode == "navigate"
    return "text/html" in (request.headers.get("Accept") or "")


@app.before_request
def _move_url_token_to_cookie():
    """Old links, bookmarks and home-screen icons may still carry ?t=<session token>.

    Swap it into the HttpOnly cookie once and redirect to the same page without
    it, so the long-lived token stops showing in the address bar, history,
    screenshots, Referer headers and access logs on every later page.
    """
    path = request.path or ""
    if (request.method != "GET" or "t" not in request.args
            or not (path == "/" or path.startswith("/web"))
            or path == "/web/login" or path.startswith("/web/api")
            or request.args.get("fragment") == "1"
            or not _is_top_level_navigation()):
        return None
    from urllib.parse import urlencode as _urlencode
    token = str(request.args.get("t") or "").strip()
    kept = [(k, v) for k, v in request.args.items(multi=True)
            if k not in ("t", "auth_recover")]
    target = path + ("?" + _urlencode(kept) if kept else "")
    response = redirect(target, code=302)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Referrer-Policy"] = "no-referrer"
    if token and _is_retired_link(token):
        # 已經登入的瀏覽器照常打開；沒登入的說清楚怎麼拿新的連結。
        return response if resolve_web_token(request.cookies.get("stockbot_token")) else _retired_link_page()
    if token and resolve_web_token(token):
        response.set_cookie("stockbot_token", token, **_web_session_cookie_kwargs())
    return response


@app.before_request
def _ignore_retired_url_token():
    """API、分頁內容和表單帶著失效的 ?t= 時當作沒帶，改看 cookie。"""
    token = str(request.args.get("t") or "").strip()
    if token and request.path != "/web/login" and _is_retired_link(token):
        request.args = type(request.args)(
            [(k, v) for k, v in request.args.items(multi=True) if k != "t"])


@app.after_request
def _disable_web_page_cache(response):
    """禁用動態 HTML 快取，並輸出總耗時供 Render 日誌與瀏覽器診斷。"""
    path = request.path or ""
    if path.startswith("/static/") and response.status_code in (200, 304):
        # 網址帶版本號的檔案留在手機上，不必每次打開 App 都把六十幾個檔案再問一遍。
        # X-Asset 是內容代碼，Service Worker 用它發現「內容改了、版本號忘了加」的檔案。
        if request.args.get("v"):
            response.headers["Cache-Control"] = "public, max-age=604800"
        code = static_hash(path[len("/static/"):])
        if code:
            response.headers["X-Asset"] = code
    if path.startswith("/web"):
        # 這兩個檔案是所有頁面共用且不含使用者資料的固定資產。原本 no-store
        # 會讓手機每次切頁都重新請求；若 Gunicorn 正忙著等 DB，連 400 bytes 的
        # manifest/icon 都會排隊數秒。只對固定資產使用瀏覽器快取，動態頁面仍 no-store。
        if path in {"/web/manifest.json", "/web/app-icon.svg"}:
            response.headers["Cache-Control"] = "public, max-age=86400, stale-while-revalidate=604800"
            response.headers.pop("Pragma", None)
            response.headers.pop("Expires", None)
        else:
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"

        # 大型 HTML/JSON fragment 可壓縮到原始大小的一小部分；減少 iPhone 行動網路傳輸，
        # 只有客戶端明確接受 gzip、內容至少 1 KiB 且尚未編碼時才壓縮。
        # 這是傳輸層處理，不改 HTML/JS 內容或前端互動。
        accepts_gzip = "gzip" in (request.headers.get("Accept-Encoding", "").lower())
        compressible = (response.mimetype.startswith("text/") or
                        response.mimetype in ("application/json", "application/javascript"))
        if (accepts_gzip and compressible and response.status_code not in (204, 206, 304)
                and request.method != "HEAD" and not response.direct_passthrough
                and not response.headers.get("Content-Encoding")
                and not response.headers.get("Content-Range")):
            try:
                original_body = response.get_data()
                if len(original_body) >= 1024:
                    compressed_body = gzip.compress(original_body, compresslevel=5, mtime=0)
                    if len(compressed_body) < len(original_body):
                        response.set_data(compressed_body)
                        response.headers["Content-Encoding"] = "gzip"
                        response.headers.add("Vary", "Accept-Encoding")
            except Exception as compression_error:
                print("⚠️ HTTP gzip 壓縮略過：%s" % compression_error, flush=True)

        started = request.environ.get("stockbot_request_started_at")
        if started is not None:
            elapsed_ms = max(0.0, (time.monotonic() - started) * 1000.0)
            # Server-Timing 可供瀏覽器網路面板讀取；只暴露此請求的毫秒數。
            response.headers["Server-Timing"] = "app;dur=%.1f" % elapsed_ms
            key_pages = {"/web/portfolio", "/web/positions", "/web/leaderboard",
                         "/web/workbench", "/web/screener"}
            if elapsed_ms >= 800 or path in key_pages:
                fragment = "1" if request.args.get("fragment") == "1" else "0"
                size = response.headers.get("Content-Length", "-")
                encoding = response.headers.get("Content-Encoding", "identity")
                print("⏱️ HTTP_PAGE path=%s method=%s status=%s fragment=%s ms=%.0f bytes=%s encoding=%s" %
                      (path, request.method, response.status_code, fragment, elapsed_ms, size, encoding),
                      flush=True)
    refresh_job = request.environ.pop("stockbot_homepage_shared_refresh", None)
    if refresh_job:
        try:
            _schedule_homepage_shared_data_refresh(*refresh_job)
        except Exception as refresh_error:
            print("⚠️ 首頁共享資料背景刷新未能啟動：%s" % refresh_error, flush=True)
    return response


def _retired_link_page():
    response = make_response(render_page("連結已失效", RETIRED_LINK_HTML), 401)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _demo_gate():
    """「先逛逛」的訪客：清單內的頁面放行（回 None），其餘回「要登入才能用」。"""
    api = request.path.startswith("/web/api/")
    if demo_mode.allows(request):
        plain = demo_mode.without_force(request)
        if plain:
            return redirect(plain)
        if not demo_mode.too_busy():
            return None
        return "", 429, {"Retry-After": "60"}
    if api or "application/json" in (request.headers.get("Accept") or ""):
        return jsonify({"ok": False, "demo": True, "error": demo_mode.BLOCKED_TEXT}), 403
    if request.args.get("fragment") == "1":
        return make_response(demo_mode.BLOCKED_HTML)
    return render_page("要登入才能用", demo_mode.BLOCKED_HTML), 403


def web_login_required(view):
    """未登入就導向說明頁，不直接報錯——使用者可能只是連結過期。"""
    @wraps(view)
    def wrapper(*args, **kwargs):
        uid = current_web_user()
        if not uid and demo_mode.visiting(request):
            blocked = _demo_gate()
            if blocked is not None:
                return blocked
            uid = demo_mode.UID
        if uid:
            # 外框用來分辨「這個分頁快取是誰的」，只放雜湊，不放原始帳號。
            flask_g.web_uid = uid
        if not uid:
            # fragment 不能回完整 HTML 登入頁；否則 loading shell 會把整頁
            # 登入畫面塞進既有 content，造成 LINE WebView 看似突然跳頁。
            if request.args.get("fragment") == "1":
                return make_response("AUTH_EXPIRED", 401,
                                     {"X-StockBot-Auth": "expired"})
            return render_page("需要登入", NEED_LOGIN_HTML), 401
        # 功能開關實際攔截對應頁面；fragment 也檢查，避免 SPA 繞過開關。
        feature_gate = {
            '/web/portfolio': 'portfolio', '/web/positions': 'positions',
            '/web/leaderboard': 'leaderboard', '/web/workbench': 'screener',
            '/web/trades': 'trades',
            '/web/settings': 'settings', '/web/api/settings/theme': 'settings', '/web/more': 'more',
            '/web/chips': 'chips', '/web/active-etf': 'etf',
            '/web/active-etf/shadow-funds.json': 'etf', '/web/active-etf/leader.json': 'etf',
            '/web/premarket': 'premarket',
        }
        gate_key = feature_gate.get(request.path)
        if request.path == '/web/screener':
            mode = request.args.get('mode', 'blackhorse')
            gate_key = 'radar' if mode == 'radar' else 'blackhorse' if mode == 'blackhorse' else 'screener'
        if gate_key and not is_admin(uid) and not _admin_feature_enabled(gate_key):
            blocked = _admin_feature_block(uid, gate_key)
            if blocked is not None:
                return blocked

        # fragment 請求只是同一頁的載入片段，不重複計算成一次使用。
        if request.args.get("fragment") != "1":
            path = request.path
            feature = {
                "/web/portfolio": "portfolio",
                "/web/positions": "positions",
                "/web/leaderboard": "leaderboard",
                "/web/workbench": "screener",
                "/web/trades": "trades",
                "/web/more": "more",
                "/web/settings": "settings",
            }.get(path)
            if path == "/web/screener":
                mode = request.args.get("mode", "blackhorse")
                feature = "radar" if mode == "radar" else "blackhorse" if mode == "blackhorse" else "screener"
            if feature and uid != demo_mode.UID:
                record_activity_in_background(uid, feature, action="open", source="web")

        # V226：LINE／外部瀏覽器直接打開完整端點時，先秒回首頁同款全螢幕 Loader。
        # 之前只有部分頁面自己呼叫 render_loading_shell；LINE 直接進入的
        # 個股、盤前、盤後、新聞、ETF 等端點仍會先在伺服器上計算，
        # LINE WebView 因此會先出現「讀取中」＋大片白屏。
        # 這裡統一在真正頁面計算前先送出 Loader，之後由 fragment=1 取內容。
        direct_shells = {
            "/web/portfolio": ("今日", "portfolio", ["正在讀取市場資料…", "正在整理你的持股行情…", "正在完成今日市場判讀…"], False),
            "/web/positions": ("持股", "positions", ["正在讀取你的持股…", "正在抓即時報價…", "正在計算損益與權重…"], True),
            "/web/premarket": ("盤前變化", "premarket", ["正在讀取盤前資料…", "正在整理法人與題材…", "正在完成盤前判讀…"], False),
            "/web/stock": ("個股分析", "screener", ["正在讀取個股行情…", "正在整理法人與估值…", "正在完成個股分析…"], False),
            "/web/chips": ("籌碼超人", "screener", ["正在讀取法人資料…", "正在整理資金方向…", "正在組裝籌碼分析…"], False),
            "/web/trades": ("交易紀錄", "trades", ["正在讀取交易紀錄…", "正在計算統計…"], False),
            "/web/leaderboard": ("排行榜", "leaderboard", ["正在讀取排行榜…", "正在整理績效資料…"], False),
            "/web/settings": ("設定", "settings", ["正在讀取設定…", "正在整理你的偏好…"], False),
            "/web/more": ("更多", "more", ["正在讀取功能清單…", "正在整理可用功能…"], False),
            "/web/leaderboard/history": ("排行榜歷史", "leaderboard", ["正在讀取歷史排名…", "正在整理賽季資料…"], False),
            "/web/position-trend": ("持股走勢", "positions", ["正在讀取持股資料…", "正在整理走勢資料…"], False),
            "/web/calendar": ("行事曆", "more", ["正在讀取這個月的大事…"], False),
            "/web/medals": ("成就勳章", "more", ["正在核對你的紀錄…"], False),
            "/web/industry-map": ("產業地圖", "industry_map", ["正在讀取產業收盤資料…", "正在計算族群強弱…", "正在完成產業地圖…"], False),
            "/web/stocks": ("個股概況", "stocks", ["正在讀取你的持股與自選股…", "正在整理基本面與籌碼重點…"], False),
            # 點手機推播會直接整頁開啟通知台；先回外殼，內容讀好再放進來。
            "/web/notifications": ("通知台", "notifications", ["正在讀取最近 14 天通知…", "正在整理分類…"], False),
        }
        # 選股工作台／screener 內有自己的特殊導覽與 redirect 邏輯，另外處理。
        shell_cfg = direct_shells.get(request.path)
        if request.method == "GET" and request.args.get("fragment") != "1" and request.args.get("_nav") != "1" and shell_cfg:
            stitle, snav, sstages, sstaged = shell_cfg
            return render_loading_shell(stitle, snav, sstages, note="資料準備完成後自動進入頁面。", staged=sstaged)

        if request.method == "GET" and request.path == "/web/workbench" and request.args.get("fragment") != "1" and request.args.get("_nav") != "1":
            return render_loading_shell("選股工作台", "screener", ["正在讀取選股資料…", "正在整理五大因子與策略…", "正在完成選股工作台…"], note="資料準備完成後自動進入選股工作台。", staged=False)

        if request.method == "GET" and request.path == "/web/screener" and request.args.get("fragment") != "1" and request.args.get("_nav") != "1" and request.args.get("mode", "blackhorse") not in ("review", "radar"):
            return render_loading_shell("選股", "screener", ["正在讀取選股資料…", "正在整理候選名單…", "正在完成選股頁面…"], note="資料準備完成後自動進入選股頁面。", staged=False)

        if not _is_web_preload():
            return view(uid, *args, **kwargs)
        if not _web_preload_lock.acquire(blocking=False):
            # 只是另一個預載正在跑：請前端稍後再試，不用長時間暫停。
            return "", 429, {"Retry-After": "8"}
        try:
            # 持股、更多只是組一頁，不用留重運算那麼多記憶體；門檻一樣高會幾乎每次被拒。
            reserve = 96 if request.path in ("/web/positions", "/web/more") else 120
            if not _background_work_memory_safe(reserve_mb=reserve, label="網頁預載 " + request.path):
                return "", 429, {"Retry-After": "120"}
            return view(uid, *args, **kwargs)
        finally:
            _web_preload_lock.release()
    return wrapper


@app.errorhandler(PositionsDataUnavailable)
def _positions_data_unavailable(exc):
    if request.method == "POST":
        message = (
            "資料庫連線中斷，這次操作結果目前無法確認。請勿重複送出新增／賣出；"
            "稍後重新整理持股頁並檢查操作日報。"
        )
    else:
        message = (
            "資料庫連線中斷，持股資料暫時無法讀取。系統不會把讀取失敗當成零持股；"
            "請稍後重新整理。"
        )
    body = (
        '<section class="position-data-error" role="alert">'
        '<h2>持股資料暫時無法確認</h2>'
        f'<p>{html.escape(message)}</p>'
        '<a href="/web/positions" data-no-busy="1">重新整理持股</a>'
        '</section>'
    )
    response = respond_page("持股資料暫時無法確認", body, "positions")
    response.status_code = 503
    return response
