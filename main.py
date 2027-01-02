"""網站入口：載入各頁面與排程的檔案、建立資料表、啟動背景工作。"""

# glibc gives every thread its own malloc arena; with gunicorn threads plus background
# jobs the freed-but-unreturned memory in each arena added tens of MiB on a 512 MiB
# instance. Two arenas is plenty for this workload (no effect on non-glibc systems).
try:
    import ctypes as _ctypes_arena
    _ctypes_arena.CDLL(None).mallopt(-8, 2)  # M_ARENA_MAX
except Exception:
    pass

import line_messages  # noqa: F401 載入時登記網址或背景工作
import app_installs  # noqa: F401 載入時登記網址或背景工作
import gzip
import os
import daily_gaps  # noqa: F401 載入時登記網址或背景工作
import db_usage
import inst_store  # noqa: F401 載入時登記網址或背景工作
import snapshot_cache  # noqa: F401 載入時登記網址或背景工作
import price_levels  # noqa: F401 載入時登記網址或背景工作
import price_limits  # noqa: F401 載入時登記網址或背景工作
import live_quotes  # noqa: F401 載入時登記網址或背景工作
import threading
import market_quotes  # noqa: F401 載入時登記網址或背景工作
from web_process import on_web_process_start
import taiex_reduction  # noqa: F401 載入時登記網址或背景工作
import taiex_line_cards  # noqa: F401 載入時登記網址或背景工作
import demo_mode  # noqa: F401 載入時登記網址或背景工作
import line_cards  # noqa: F401 載入時登記網址或背景工作
import welcome_pages  # noqa: F401 載入時登記網址或背景工作
import leaderboard_view  # noqa: F401 載入時登記網址或背景工作
import caution  # noqa: F401 載入時登記網址或背景工作
import trade_journal
from flask import request
from tw_calendar import closed_day_label, taiwan_now, taiwan_today

APP_BUILD = "V292_HOME_LIGHT"

from page_shell import WORKBENCH_ROUTE_CSS, render_page
from shell_assets import shell_asset
import daily_home_context  # noqa: F401 載入時登記網址或背景工作
import home_page  # noqa: F401 載入時登記網址或背景工作
from positions_page import _journal_changed
import home_prices  # noqa: F401 載入時登記網址或背景工作

# V261: history is slow-changing data. Keep useful in-process series and refresh it
# in the background, rather than making every 4-minute cache miss read a large JSONB
# snapshot or synchronously redownload 3 months of Yahoo data.
_HOMEPAGE_QUOTE_MAP_MEMORY_TTL = max(3600.0, float(os.environ.get("HOMEPAGE_QUOTE_MAP_MEMORY_TTL_SECONDS", "21600")))

from background_jobs import (
    RENDER_MEMORY_LIMIT_MB, _background_work_memory_safe, _current_process_rss_bytes, mark_job_boot,
    run_in_background,
)
import etf_rankings  # noqa: F401 載入時登記網址或背景工作
import trade_charts  # noqa: F401 載入時登記網址或背景工作
import page_caches  # noqa: F401 載入時登記網址或背景工作
from fugle_quotes import _apply_fugle_browser_quotes, _fugle_background_service, _fugle_background_view
from price_history import _daily_bars
import json
from premarket_changes import init_premarket_change_tables
import today_changes  # noqa: F401 載入時登記網址或背景工作
from daily_jobs import (
    _do_warmup, _market_monitor_tick, _schedule_daily_snapshot_recovery, _short_term_service,
    _warm_home_cards,
)
from web_app import _stockbot_background_jobs_enabled, app, web_login_required
from push_service import send_web_push
import login_pages  # noqa: F401 載入時登記網址或背景工作
import line_bot  # noqa: F401 載入時登記網址或背景工作
from stock_quotes import _fetch_twse_mis_quotes, stock_display_name
import etf_info  # noqa: F401 載入時登記網址或背景工作
import public_pages  # noqa: F401 載入時登記網址或背景工作
import db_core  # noqa: F401 載入時登記網址或背景工作
from db_core import get_db_connection, release_db_connection
from db_schema import init_db

init_db()

from user_accounts import (
    WEB_UI_THEMES, _WEB_SESSION_CACHE, _WEB_SESSION_CACHE_LOCK, _activity_feature_label,
    _hash_legacy_web_sessions, _theme_preferences_store, _web_csrf_user_signature, csrf_hidden_input,
    current_web_user, is_admin, valid_web_csrf,
)
import push_jobs  # noqa: F401 載入時登記網址或背景工作
import account_delete  # noqa: F401 載入時登記網址或背景工作
import admin_console as _admin_console
import line_link  # noqa: F401 載入時登記網址或背景工作
import web_push  # noqa: F401 載入時登記網址或背景工作
import admin_pages  # noqa: F401 載入時登記網址或背景工作
from flask import make_response, redirect
import positions_store  # noqa: F401 載入時登記網址或背景工作
import position_ledger  # noqa: F401 載入時登記網址或背景工作
import position_records  # noqa: F401 載入時登記網址或背景工作
import pick_records  # noqa: F401 載入時登記網址或背景工作
import home_quotes  # noqa: F401 載入時登記網址或背景工作
import position_history  # noqa: F401 載入時登記網址或背景工作
import leaderboard_data  # noqa: F401 載入時登記網址或背景工作
import institutional_flows  # noqa: F401 載入時登記網址或背景工作
import screener_engine  # noqa: F401 載入時登記網址或背景工作
import industry_data  # noqa: F401 載入時登記網址或背景工作
import shared_snapshots  # noqa: F401 載入時登記網址或背景工作
import monthly_revenue  # noqa: F401 載入時登記網址或背景工作
from revenue_backfill import backfill_revenue_history
import stock_valuation  # noqa: F401 載入時登記網址或背景工作
import stock_scores  # noqa: F401 載入時登記網址或背景工作
import line_links  # noqa: F401 載入時登記網址或背景工作
import review_pages  # noqa: F401 載入時登記網址或背景工作
import world_quotes  # noqa: F401 載入時登記網址或背景工作
from market_index import (
    _fetch_official_daily_close_quotes, _parse_official_close_trade_date, set_industry_close_store,
)
import watchlist_scores  # noqa: F401 載入時登記網址或背景工作
import cum_revenue_repair  # noqa: F401 載入時登記網址或背景工作
from check_pages import _invalidate_revenue_quality_caches, _verify_repaired_revenue
import stock_pages  # noqa: F401 載入時登記網址或背景工作
import stock_news  # noqa: F401 載入時登記網址或背景工作
import leaderboard_page  # noqa: F401 載入時登記網址或背景工作
from futures_snapshot import _taiex_reduction_connect
import shell_styles  # noqa: F401 載入時登記網址或背景工作
import static_pages  # noqa: F401 載入時登記網址或背景工作
import workbench_pages  # noqa: F401 載入時登記網址或背景工作
import asset_versions  # noqa: F401 載入時登記網址或背景工作


@app.route("/assets/workbench-route.css")
def workbench_route_css():
    response = make_response(WORKBENCH_ROUTE_CSS)
    response.headers["Content-Type"] = "text/css; charset=utf-8"
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@app.route("/assets/shell-<name>")
def shell_asset_file(name):
    asset = shell_asset(name)
    if asset is None:
        # 剛重開機、還沒有人開過頁面：先組一頁，讓內容登記進來。
        render_page("台股 BOT", "")
        asset = shell_asset(name)
    if asset is None:
        return "", 404
    version, packed, content_type = asset
    if "gzip" in request.headers.get("Accept-Encoding", "").lower():
        response = make_response(packed)
        response.headers["Content-Encoding"] = "gzip"
    else:
        response = make_response(gzip.decompress(packed))
    response.headers["Content-Type"] = content_type
    response.headers["Vary"] = "Accept-Encoding"
    response.headers["Cache-Control"] = (
        "public, max-age=31536000, immutable" if request.args.get("v") == version else "no-store")
    return response


import push_pages  # noqa: F401 載入時登記網址或背景工作
from site_switches import _maintenance_state
import install_images
import twse_relay  # 證交所連不上時的備援；載入時接管對證交所的要求

install_images.register(app)
twse_relay.register(app)


@app.before_request
def _enforce_web_maintenance():
    path=request.path or ""
    if not path.startswith("/web") or path in ("/web/login","/web/maintenance"): return None
    uid=current_web_user()
    if uid and is_admin(uid): return None
    state=_maintenance_state()
    if not state.get("active"): return None
    if path.startswith("/web/api/") or request.args.get("fragment")=="1":
        return make_response(json.dumps({"maintenance":True,"state":state},ensure_ascii=False),503,{"Content-Type":"application/json; charset=utf-8","Retry-After":"60"})
    return redirect("/web/maintenance")


import main_pages  # noqa: F401 載入時登記網址或背景工作

trade_journal.register(
    app, request=request, login_required=web_login_required, connect=lambda: get_db_connection(),
    release=lambda conn: release_db_connection(conn), today=taiwan_today, csrf_ok=valid_web_csrf,
    reply=lambda payload, status=200: _workbench_json_response(payload, status),
    name_of=lambda code: stock_display_name(code), bars=lambda code: _daily_bars().get(code), changed=_journal_changed)

import home_cards  # noqa: F401 載入時登記網址或背景工作
import company_stores  # noqa: F401 載入時登記網址或背景工作
import trade_fees  # noqa: F401 載入時登記網址或背景工作
from review_store import _workbench_json_response
import zone_notices  # noqa: F401 載入時登記網址或背景工作
import trades_page  # noqa: F401 載入時登記網址或背景工作
from account_pages import _purge_deleted_accounts
import active_etf_pages  # noqa: F401 載入時登記網址或背景工作
import home_assets  # noqa: F401 載入時登記網址或背景工作

# ── 每日盤前變化偵測初始化 ──
# 放在 compute_screener_rows 定義之後，避免單檔主程式啟動時先引用尚未建立的名稱。
init_premarket_change_tables()

import workbench_styles  # noqa: F401 載入時登記網址或背景工作


def _short_term_display_quotes(codes, stock_meta, intraday, scan=False):
    suffixes = {}
    for code in codes:
        suffix = short_term_market_suffix(stock_meta[code].get("market"))
        if suffix:
            suffixes[code] = suffix

    now = taiwan_now()
    if intraday:
        options = {"batch_size": 8, "single_recovery_limit": 6} if scan else {}
        quotes = _fetch_twse_mis_quotes(codes, market_suffix=suffixes, force_refresh=True,
                                        cache_result=False, quick_mode=True, **options)
    else:
        quotes = _fetch_official_daily_close_quotes(codes, market_suffix=suffixes, now=now)
    result = {}
    for code, item in quotes.items():
        quote_date = _parse_official_close_trade_date(item.get("close_date"))
        if (quote_date != now.date() or not item.get("close") or
                not item.get("has_live_trade_price") or
                bool(item.get("close_is_final")) == intraday):
            continue
        result[code] = {
            "price": item["close"], "change_pct": item.get("pct"),
            "date": quote_date.isoformat(), "time": item.get("close_time"),
            "final": not intraday, "source": item.get("source"),
        }
        if intraday:
            result[code].update(open=item.get("open"), high=item.get("high"),
                                low=item.get("low"), volume=item.get("volume"))
    return result


import industry_map_store  # noqa: F401 載入時登記網址或背景工作
from industry_pages import _industry_map_store
import corporate_actions  # noqa: F401 載入時登記網址或背景工作
import watch_tags  # noqa: F401 載入時登記網址或背景工作
import swing_jobs  # noqa: F401 載入時登記網址或背景工作
import medal_pages  # noqa: F401 載入時登記網址或背景工作
from short_term import (
    create_blueprint as create_short_term_blueprint, market_suffix as short_term_market_suffix,
)

app.register_blueprint(create_short_term_blueprint(
    login=web_login_required, service=_short_term_service))

from settings_theme import create_blueprint as create_settings_theme_blueprint

app.register_blueprint(create_settings_theme_blueprint(
    web_login_required=web_login_required, valid_csrf=valid_web_csrf,
    store_factory=_theme_preferences_store, themes=WEB_UI_THEMES))

from revenue_repair_routes import create_blueprint as create_revenue_repair_blueprint

app.register_blueprint(create_revenue_repair_blueprint(
    _taiex_reduction_connect, lambda conn: conn.close(),
    _invalidate_revenue_quality_caches, _verify_repaired_revenue))

import fugle_background  # noqa: F401 載入時登記網址或背景工作

set_industry_close_store(_industry_map_store)

import price_alert_service  # noqa: F401 載入時登記網址或背景工作
import price_alerts  # noqa: F401 載入時登記網址或背景工作
from quote_lab import create_blueprint as create_quote_lab_blueprint

app.register_blueprint(create_quote_lab_blueprint(
    web_login_required=web_login_required,
    render_page=render_page,
    get_db_connection=get_db_connection,
    release_db_connection=release_db_connection,
    csrf_token=_web_csrf_user_signature,
    valid_csrf=valid_web_csrf,
    apply_quotes=_apply_fugle_browser_quotes,
    background_service=_fugle_background_service,
    apply_background=lambda uid, rows: _fugle_background_view(uid, rows),
    market_closed=closed_day_label,
))


def _start_boot_background_jobs():
    """開機後的計時工作，跑在服務網頁的程序裡（見 web_process.py）。"""
    mark_job_boot()

    def later(seconds, job):
        timer = threading.Timer(seconds, job)
        timer.daemon = True
        timer.start()

    enabled = _stockbot_background_jobs_enabled()
    if enabled:
        later(25, _warm_home_cards)
    else:
        print("⏸️ STOCKBOT_BACKGROUND_JOBS=0：這台伺服器不啟動開機背景排程", flush=True)
    if os.environ.get("DATABASE_URL"):
        # 部署時新舊 process 會短暫並存；舊版只認明文權杖，等 10 分鐘舊版下線後
        # 才把剩下的明文列一次改存雜湊（用到時也會個別轉換）。
        later(600, _hash_legacy_web_sessions)
        later(180, _purge_deleted_accounts)   # 漏跑（主機睡著）時開機補清封存帳號
        if enabled:
            later(90, backfill_revenue_history)   # 缺漏月份的月營收，補齊後自動跳過
            _schedule_daily_snapshot_recovery()
            later(60, _market_monitor_tick)


def _admin_console_forget_sessions(target):
    with _WEB_SESSION_CACHE_LOCK:
        for key in [k for k, v in _WEB_SESSION_CACHE.items() if v[1] == str(target)]:
            _WEB_SESSION_CACHE.pop(key, None)


def _admin_console_memory():
    info = _admin_console.memory_info()
    info["rss_mb"] = _current_process_rss_bytes() / 1048576 or info["rss_mb"]
    info["limit_mb"] = float(RENDER_MEMORY_LIMIT_MB or 512)
    return info


def _admin_console_db_download():
    meter = db_usage.METER
    with meter.lock:
        return meter.total, dict(meter.parts)


_admin_console.register(
    app, db=get_db_connection, release=release_db_connection, is_admin=is_admin,
    login_required=web_login_required, csrf_ok=valid_web_csrf, csrf_input=csrf_hidden_input,
    render_page=render_page, current_user=current_web_user, feature_label=_activity_feature_label,
    forget_sessions=_admin_console_forget_sessions,
    push=lambda uid, title, body, url, tag: send_web_push(uid, title, body, url, tag=tag),
    memory=_admin_console_memory, db_download=_admin_console_db_download,
    memory_ok=lambda name: (_background_work_memory_safe(reserve_mb=200, label="後台手動重跑 " + name), "主機記憶體已接近上限"),
    job_actions={"預熱快取": lambda: run_in_background("預熱快取", _do_warmup)},
)

import market_scan_memory

market_scan_memory.register(globals())
on_web_process_start(_start_boot_background_jobs)
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
