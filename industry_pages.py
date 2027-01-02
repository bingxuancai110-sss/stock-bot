"""產業地圖：收盤存檔、名冊更新與頁面。"""
import gzip
import re
import threading
import time
from background_jobs import _background_work_memory_safe, run_in_background
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from db_core import get_db_connection, release_db_connection
from flask import make_response, request
from futures_snapshot import _taiex_reduction_connect
from industry_data import TPEX_BASE, TWSE_BASE, _pick, fetch_json_bulk
from industry_map_store import IndustryStore
from institutional_flows import _INST_STORE
from market_index import _fetch_official_daily_close_market
from page_shell import respond_page
from stock_quotes import industry_name
from tw_calendar import _taiwan_post_close, as_taiwan_datetime, is_twse_trading_day, taiwan_now, taiwan_today
from web_app import app, web_login_required


_industry_map_store = IndustryStore(
    lambda: _taiex_reduction_connect(connect_timeout=4), lambda conn: conn.close(),
    is_twse_trading_day, safe=lambda reserve_mb: _background_work_memory_safe(reserve_mb=reserve_mb, label="產業地圖"),
    probe_connect=get_db_connection, probe_release=release_db_connection, inst_day=_INST_STORE.day)


def _industry_expected_close(now=None):
    now = now or taiwan_now()
    day = now.date() if _taiwan_post_close(now) else now.date() - timedelta(days=1)
    for _ in range(20):
        if is_twse_trading_day(day):
            return day.isoformat()
        day -= timedelta(days=1)
    return ""


def _queue_industry_close_retry(now):
    if not (14 <= now.hour < 22 and is_twse_trading_day(now.date())):
        return
    day = now.date().isoformat()
    store = _industry_map_store
    if all(store.written.get(market) == day for market in ("twse", "tpex")):
        return
    try:
        if store.latest_completed_day(day) == day:
            # Both rows were validated and saved, possibly by another worker.
            store.written.update(twse=day, tpex=day)
            return
    except Exception as exc:
        print("產業地圖收盤補抓狀態暫緩：" + type(exc).__name__, flush=True)
        return
    run_in_background("產業地圖收盤補抓", _record_industry_market_close)


def _record_industry_market_close():
    """Archive both official market closes without running the full daily snapshot."""
    if not _background_work_memory_safe(reserve_mb=80, label="產業地圖收盤保存"):
        return "稍後再試"
    now = taiwan_now()
    if not _taiwan_post_close(now) or not is_twse_trading_day(now.date()):
        return "非交易日收盤後"
    store = _industry_map_store
    if store.roster_day is None:
        store.snapshot()
    if not store.roster_day or (now.date() - date.fromisoformat(store.roster_day)).days >= 7:
        try:
            _refresh_industry_roster()
        except Exception as exc:
            print("產業地圖官方名冊暫緩：" + type(exc).__name__, flush=True)
    day = now.date().isoformat()
    for market in ("twse", "tpex"):
        if store.written.get(market) != day:
            _fetch_official_daily_close_market(market, now=now, requested_codes=None)
    missing = [market.upper() for market in ("twse", "tpex") if store.written.get(market) != day]
    return f"{day} 待補 {'、'.join(missing)}" if missing else f"{day} 上市與上櫃收盤皆已儲存"


def _refresh_industry_roster():
    from industry_map import ROSTER_KEY
    endpoints = (("上市", f"{TWSE_BASE}/opendata/t187ap03_L"),
                 ("上櫃", f"{TPEX_BASE}/mopsfin_t187ap03_O"))
    responses = fetch_json_bulk([endpoint for _, endpoint in endpoints])
    roster = {}
    for market, endpoint in endpoints:
        entries = {}
        for row in responses.get(endpoint) or []:
            code = _pick(row, "公司代號", "SecuritiesCompanyCode")
            if not re.fullmatch(r"[1-9]\d{3}", code) or code.startswith("91"):
                continue
            names = ("公司簡稱", "CompanyAbbreviation", "公司名稱", "CompanyName")
            value = _pick(row, "已發行普通股數或TDR原股發行股數", "OrdinaryShares",
                          "IssuedCommonShares", "NumberOfSharesIssued", "已發行普通股數")
            shares = int(value.replace(",", "")) if value.replace(",", "").isdigit() else None
            industry = _pick(row, "產業別", "SecuritiesIndustryCode")
            entries[code] = [_pick(row, *names) or code, market,
                             industry_name(industry) if industry else "其他", shares]
        if len(entries) < (800 if market == "上市" else 650) or entries.keys() & roster.keys():
            return
        roster.update(entries)
    day = taiwan_today().isoformat()
    _industry_map_store.write(ROSTER_KEY, day, roster, replace=True)
    _industry_map_store.roster_day, _industry_map_store.roster = day, roster

_INDUSTRY_RENDER_CACHE = {}

_INDUSTRY_RENDER_CACHE_LOCK = threading.Lock()

# 內容只跟收盤資料和名冊走，兩者都在鍵裡；放久一點，背景才不用每半小時重算同一頁。
_INDUSTRY_RENDER_CACHE_SECONDS = 6 * 3600.0

_INDUSTRY_RENDER_CACHE_MAX = 24


def _industry_render_cached(render, catalogue, days, inst, args, **kwargs):
    """產業地圖內容與使用者無關（收藏在裝置端），資料只在收盤後變動。
    60 天歷史在 Render 上組裝要 8～13 秒、輸出約 1.5 MB，同一份資料重算沒有意義。"""
    key = (len(days), days[-1]["day"] if days else None, len(inst or {}),
           len(getattr(catalogue, "groups", ()) or ()), len(getattr(catalogue, "stocks", ()) or ()),
           getattr(catalogue, "version", None),
           tuple(sorted((k, tuple(args.getlist(k))) for k in args.keys()
                        if k not in {"t", "fragment", "_nav", "refresh"})),
           tuple(sorted(kwargs.items())))
    now = time.monotonic()
    with _INDUSTRY_RENDER_CACHE_LOCK:
        hit = _INDUSTRY_RENDER_CACHE.get(key)
    if hit and now - hit[0] < _INDUSTRY_RENDER_CACHE_SECONDS:
        return hit[1]
    body = render(catalogue, days, inst, args, **kwargs)
    with _INDUSTRY_RENDER_CACHE_LOCK:
        if len(_INDUSTRY_RENDER_CACHE) >= _INDUSTRY_RENDER_CACHE_MAX:
            _INDUSTRY_RENDER_CACHE.pop(min(_INDUSTRY_RENDER_CACHE, key=lambda k: _INDUSTRY_RENDER_CACHE[k][0]))
        _INDUSTRY_RENDER_CACHE[key] = (now, body)
    return body


# 開頁面直接用手上那份；有沒有更新由下面的背景預建每十分鐘去看，不讓人等資料庫。
_INDUSTRY_PAGE_MAX_AGE = 3600.0


def _industry_map_body(args, max_age=_INDUSTRY_PAGE_MAX_AGE):
    from industry_map_ui import render
    expected = _industry_expected_close()
    catalogue, days, inst, updated, roster_confirmed = _industry_map_store.snapshot(
        expected=expected, force=args.get("refresh") == "1", max_age=max_age)
    published = None
    if expected and (not days or days[-1]["day"] < expected):
        try:
            published = _industry_map_store.latest_completed_day(expected)
        except Exception as exc:
            print("產業地圖存檔日期讀取暫緩：" + type(exc).__name__, flush=True)
    return _industry_render_cached(
        render, catalogue, days, inst, args,
        expected=expected, published=published,
        updated=as_taiwan_datetime(updated).strftime("%m/%d %H:%M") if updated else None,
        roster_confirmed=roster_confirmed)

_INDUSTRY_WARM_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="industry-warm")

_industry_warm_lock = threading.Lock()

_industry_warm_next = 0.0

_INDUSTRY_WARM_SECONDS = 600.0

# 剛打開 App 時主機正忙著送第一頁，預建晚一點再跑，不跟它搶。
_INDUSTRY_WARM_DELAY_SECONDS = 20.0


def _warm_industry_map_in_background():
    """Build the default industry map before anyone opens it.

    A cold build (after a deploy, or once the day's close is archived) took
    30-40 s on the small Render CPU while the visitor waited. A page visit now
    starts it in the background at most every 10 minutes; when the render cache
    already holds the current data this is a cheap cache hit.
    """
    global _industry_warm_next
    if time.monotonic() < _industry_warm_next or not _industry_warm_lock.acquire(blocking=False):
        return False
    _industry_warm_next = time.monotonic() + _INDUSTRY_WARM_SECONDS

    def run():
        try:
            time.sleep(_INDUSTRY_WARM_DELAY_SECONDS)
            if not _background_work_memory_safe(reserve_mb=80, label="產業地圖預熱"):
                return
            from werkzeug.datastructures import ImmutableMultiDict
            started = time.perf_counter()
            _industry_map_body(ImmutableMultiDict(), max_age=180.0)
            ms = (time.perf_counter() - started) * 1000
            if ms > 1000:
                print(f"⏱️ 產業地圖背景預建 {ms:.0f}ms", flush=True)
        except Exception as exc:
            print(f"產業地圖背景預建暫緩：{type(exc).__name__}", flush=True)
        finally:
            _industry_warm_lock.release()

    try:
        _INDUSTRY_WARM_EXECUTOR.submit(run)
    except Exception:
        _industry_warm_lock.release()
        return False
    return True


@app.get("/web/industry-map/concepts")
@web_login_required
def web_industry_concepts(uid):
    """概念股排行的走勢和成分股。打開排行分頁才抓，不再塞進每一次的產業地圖。"""
    from industry_map_ui import CONCEPT_PERIODS, concept_data
    part = request.args.get("part", "1")
    if part != "stocks":
        part = int(part) if part in {str(n) for n in CONCEPT_PERIODS} else 1
    catalogue, days, *_ = _industry_map_store.snapshot(
        expected=_industry_expected_close(), max_age=_INDUSTRY_PAGE_MAX_AGE)
    packed = concept_data(catalogue, days, part)
    if "gzip" in request.headers.get("Accept-Encoding", "").lower():
        response = make_response(packed)
        response.headers["Content-Encoding"] = "gzip"
    else:
        response = make_response(gzip.decompress(packed))
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    response.headers["Vary"] = "Accept-Encoding"
    return response


@app.get("/web/industry-map")
@web_login_required
def web_industry_map(uid):
    response = make_response(respond_page("產業地圖", _industry_map_body(request.args), "industry_map"))
    response.headers["Cache-Control"] = "private, no-store"
    return response
