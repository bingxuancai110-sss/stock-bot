"""通知台、週月年回顧、行事曆。"""
import threading
import time
from admin_pages import _international_calendar_events
from company_stores import _exdiv_schedule
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from db_core import get_db_connection, release_db_connection
from flask import jsonify, make_response, request
from home_cards import _fetch_recent_closes
from industry_pages import _industry_map_store
from institutional_flows import _refresh_in_thread
from leaderboard_data import (
    _portfolio_official_closes, _portfolio_performance_actions, compute_twr, get_portfolio_snapshots,
    get_realized_by_date,
)
from page_shell import respond_page
from position_records import get_realized_trades
from positions_page import _year_closes
from positions_store import get_positions, merge_positions
from price_alert_service import _price_alerts
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from site_switches import _admin_feature_enabled
from stock_quotes import short_company_name, stock_display_name
from tw_calendar import (
    _TWSE_MARKET_CALENDAR, _twse_calendar_day_info, is_twse_trading_day, taiwan_now, taiwan_today,
)
from user_accounts import is_admin
from web_app import app, web_login_required
from zone_notices import _zone_alerts_of



def _line_try(label, work, default=None):
    """一張卡有好幾個資料來源，其中一個失敗就少那幾格，不讓整張卡出不來。"""
    try:
        return work()
    except Exception as exc:
        print(f"⚠️ LINE 卡片{label}讀取失敗: {type(exc).__name__}", flush=True)
        return default


def _line_dividend_text(item):
    """5 元；有配股的寫股數，沒有就不提。"""
    bits = [f"{item['cash']:g} 元"] if item.get("cash") else []
    if item.get("stock"):
        bits.append(f"千股配 {item['stock'] * 1000:,.0f} 股")
    return " ".join(bits)


def _calendar_events_between(start, end):
    """這段日子的大事：美國數據、FOMC 和台股休市，由近到遠。"""
    events, month = [], date(start.year, start.month, 1)
    while month <= end:
        events += [{"day": date.fromisoformat(item["date"]), "time": item["display_time"], "title": item["title"].split("＋")[0], "kind": "data"}
                   for item in _international_calendar_events(month.year, month.month)]
        month = (month + timedelta(days=32)).replace(day=1)
    names = {key: note for year in {start.year, end.year} for key, note in _TWSE_MARKET_CALENDAR.get(year, {}).items()}
    events += [{"day": date.fromisoformat(key), "time": "", "title": f"休市 {note.split('（')[0].removeprefix('中華民國')}", "kind": "holiday"} for key, note in names.items()
               if date.fromisoformat(key).weekday() < 5]
    return sorted((event for event in events if start <= event["day"] <= end), key=lambda event: (event["day"], event["time"]))

_NOTICE_READ_EXECUTOR = ThreadPoolExecutor(max_workers=3, thread_name_prefix="notice-read")

_NOTICE_USER_JOBS = frozenset({"leaderboard", "etf_lookup", "etf_anomaly", "holding_events", "zone", "price", "review", "ahead", "trim"})

_NOTICE_SHARED_CACHE = {}

_NOTICE_SHARED_CACHE_LOCK = threading.Lock()

_NOTICE_SHARED_SECONDS = 60.0


def _read_notice_feed(job, uid, today, refresh=False):
    """Read one category; feeds that are the same for every member are kept 60 s.

    The radar feed alone is a ~1 s query. Members' own feeds (rank, ETF watch,
    ETF anomaly preferences) are always read fresh. Callers must not mutate the
    returned events: they are shared.
    """
    if job in _NOTICE_USER_JOBS:
        return _read_notice_feed_fresh(job, uid, today)
    key = (job, str(today))
    now = time.monotonic()
    if not refresh:
        with _NOTICE_SHARED_CACHE_LOCK:
            hit = _NOTICE_SHARED_CACHE.get(key)
        if hit and now - hit[0] < _NOTICE_SHARED_SECONDS:
            return hit[1]
    value = _read_notice_feed_fresh(job, None, today)
    with _NOTICE_SHARED_CACHE_LOCK:
        for old in [k for k, v in _NOTICE_SHARED_CACHE.items() if now - v[0] >= _NOTICE_SHARED_SECONDS]:
            _NOTICE_SHARED_CACHE.pop(old, None)
        _NOTICE_SHARED_CACHE[key] = (now, value)
    return value


def _read_notice_feed_fresh(job, uid, today):
    """Read one notification category on its own pooled connection."""
    from notification_center import read_events
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            if job == "review":
                import review_show
                cur.execute("SELECT MIN(snapshot_date) FROM portfolio_snapshots WHERE user_id = %s", (str(uid),))
                return review_show.notices(taiwan_now(), is_twse_trading_day, today - timedelta(days=13), (cur.fetchone() or [None])[0])
            if isinstance(job, tuple) and job[0] == "__rotation__":
                return _industry_map_store.latest_rotation(cur, job[1], job[2])
            return read_events(cur, job, uid, today)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        release_db_connection(conn)


# 這兩類講的是現在的股價，不能拿上一份頂；查詢也小。
_NOTICE_LIVE_JOBS = frozenset({"price", "zone"})

_NOTICE_PAGES = {}      # {uid: 上一次讀到的各類通知}；只放記憶體，不多佔資料庫流量

_NOTICE_PAGES_RUNNING = set()

_NOTICE_PAGES_LOCK = threading.Lock()


def _saved_notices(uid, today, jobs):
    """今天稍早讀過的那份；換日或類別不齊就回 None，當場重讀。"""
    with _NOTICE_PAGES_LOCK:
        saved = _NOTICE_PAGES.get(uid)
    if saved and saved["day"] == today and all(job in saved["feeds"] or job in saved["unavailable"] for job in jobs):
        return saved
    return None


def _keep_notices(uid, today, at, feeds, unavailable):
    with _NOTICE_PAGES_LOCK:
        _NOTICE_PAGES.pop(uid, None)
        while len(_NOTICE_PAGES) >= 50:
            _NOTICE_PAGES.pop(next(iter(_NOTICE_PAGES)))
        _NOTICE_PAGES[uid] = {"day": today, "at": at, "feeds": feeds, "unavailable": unavailable}


def _add_rotation(feeds, today, refresh=False):
    """產業地圖那則補上輪動摘要。"""
    industry_feed = feeds.get("industry_map")
    if not industry_feed:
        return
    day, event = industry_feed[0]
    try:
        rotation = _read_notice_feed(("__rotation__", day, event.get("observed_at")), None, today, refresh)
        # The feed list is shared (cached); attach the summary to a copy.
        feeds["industry_map"] = [(day, {**event, "rotation": rotation})] + list(industry_feed[1:])
    except Exception as exc:
        print(f"通知台輪動摘要暫緩：{type(exc).__name__}", flush=True)


def _read_notice_feeds(jobs, uid, today, refresh=False):
    """讀這幾類通知，回 (各類內容, 讀不到的類別)。

    每一類各是一次遠端查詢（約 0.3～1 秒），分三條連線同時查；所有會員共用的類別再保留 60 秒。
    """
    feeds, unavailable = {}, []
    futures = [(job, _NOTICE_READ_EXECUTOR.submit(_read_notice_feed, job, uid, today, refresh))
               for job in jobs]
    for job, future in futures:
        try:
            feeds[job] = future.result(timeout=20)
        except Exception as exc:
            unavailable.append(job)
            print(f"通知台 {job} 讀取失敗：{type(exc).__name__}", flush=True)
    _add_rotation(feeds, today, refresh)
    return feeds, unavailable


def _refresh_notices(uid, today, jobs):
    """在背景把上一份換成新的；同一個人同時只跑一次，一類接一類查，不和開著的頁面搶。"""
    with _NOTICE_PAGES_LOCK:
        if uid in _NOTICE_PAGES_RUNNING:
            return
        _NOTICE_PAGES_RUNNING.add(uid)
    started = time.time()

    def run():
        try:
            feeds, unavailable = {}, []
            old = (_saved_notices(uid, today, jobs) or {}).get("feeds") or {}
            for job in jobs:
                if job in _NOTICE_LIVE_JOBS:
                    feeds[job] = []      # 每次打開都另外讀最新的，這裡只佔位
                    continue
                try:
                    feeds[job] = _read_notice_feed(job, uid, today)
                except Exception as exc:
                    print(f"通知台 {job} 背景更新失敗：{type(exc).__name__}", flush=True)
                    unavailable.append(job)
                    if job in old:
                        feeds[job] = old[job]
            if "industry_map" not in unavailable:
                _add_rotation(feeds, today)
            _keep_notices(uid, today, started, feeds, unavailable)
        finally:
            with _NOTICE_PAGES_LOCK:
                _NOTICE_PAGES_RUNNING.discard(uid)

    _refresh_in_thread(run)


@app.route("/web/notifications")
@web_login_required
def web_notifications(uid):
    from notification_center import CATEGORIES, render_center
    category = request.args.get("kind", "all")
    if category == "watchlist":
        category = "leaderboard"
    today = taiwan_today()
    admin = is_admin(uid)
    allowed = [kind for kind in CATEGORIES if admin or _admin_feature_enabled(kind)]
    refresh = request.args.get("refresh") == "1"
    jobs = allowed + (["ahead"] if "holding_events" in allowed else [])      # ahead 是最上面的「接下來」
    saved = None if refresh else _saved_notices(uid, today, jobs)
    since = request.args.get("since", type=float)
    if since is not None and not refresh and saved and saved["at"] <= since:
        # 畫面在等背景讀好的新內容，還沒好；這時不查資料庫。
        return "", 204, {"Cache-Control": "private, no-store"}
    # 到價和支撐壓力一定讀最新的；其他類別有上一份就先用，同時在背景更新。
    live = [job for job in jobs if job in _NOTICE_LIVE_JOBS] if saved else jobs
    zones = _NOTICE_READ_EXECUTOR.submit(_zone_alerts_of, uid)
    prices = _NOTICE_READ_EXECUTOR.submit(_price_alerts.waiting_of, uid)
    if saved:
        feeds, unavailable = _read_notice_feeds(live, uid, today)
        feeds = {**{job: value for job, value in saved["feeds"].items() if job not in _NOTICE_LIVE_JOBS}, **feeds}
        unavailable += [job for job in saved["unavailable"] if job not in _NOTICE_LIVE_JOBS]
        if since is None:
            _refresh_notices(uid, today, jobs)
    else:
        started = time.time()
        feeds, unavailable = _read_notice_feeds(live, uid, today, refresh)
        _keep_notices(uid, today, started, feeds, unavailable)
    center_html = render_center(category, feeds, unavailable, allowed=allowed,
                                zones=zones.result(timeout=20), prices=prices.result(timeout=20), today=today,
                                pending=saved["at"] if saved and since is None else None)
    response = make_response(respond_page("通知台", center_html, "notifications"))
    response.headers["Cache-Control"] = "private, no-store"
    return response

# ── 本週、本月、年度回顧（review_show.py 計算，static/review/ 畫面）──

_REVIEW_MAX_AGE = 4 * 366 * 86400

_REVIEW_BUILDS = {}      # {(uid, 期別): [完成了沒, 結果, 時間]}；同一份只算一次

_REVIEW_BUILDS_LOCK = threading.Lock()


def _review_record_span(uid):
    """這個人第一天和最近一天的組合紀錄。"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT MIN(snapshot_date), MAX(snapshot_date) FROM portfolio_snapshots WHERE user_id = %s", (str(uid).strip(),))
            return cur.fetchone() or (None, None)
    finally:
        release_db_connection(conn)


def _review_daily(uid, since):
    """從 since 前三個月起的組合紀錄，和每天的賺賠、報酬、大盤；回 (原始紀錄, 校正後的紀錄, 每天)。"""
    import review_show
    from portfolio_performance import repair_valuations

    snapshots = get_portfolio_snapshots(uid, days=(taiwan_today() - since).days + 100)
    if not snapshots:
        return [], [], []
    actions, traded = _portfolio_performance_actions(uid, snapshots[0]["date"], snapshots[-1]["date"])
    points, _repaired, _missing = repair_valuations(
        snapshots, actions, traded, lambda symbol, days: _portfolio_official_closes(symbol, days))
    sales = get_realized_by_date(uid, snapshots[0]["date"])
    if sales is None:
        raise RuntimeError("賣出紀錄暫時讀不到")
    segments = []
    compute_twr(points, realized=sales, segments=segments)
    return snapshots, points, review_show.daily(points, sales, segments)


def _build_review(uid, name):
    """算出一期回顧；結束了而且資料齊全的存起來，之後直接讀。回 None 表示這期沒有紀錄。"""
    import review_show
    from risk_check import smooth_splits

    kind, start, end = review_show.parse(name)
    snapshots, points, rows = _review_daily(uid, start)
    span = review_show.window(snapshots, name)
    if not span:
        return None
    lots = review_show.lots_of(get_positions(uid), get_realized_trades(uid, limit=5000))
    codes = review_show.codes_between(lots, *span)[:80]
    closes = (_fetch_recent_closes(codes, span="2y") if kind == "year" else _year_closes(codes)) if codes else {}
    closes = {code: smooth_splits(rows) for code, rows in closes.items()}
    stocks, missing = review_show.by_stock(lots, closes, *span, stock_display_name)
    final = review_show.finished(name, taiwan_now(), is_twse_trading_day)
    data = review_show.build(name, uid, points, rows, stocks, final)
    if data and final and not missing:
        _save_shared_data_snapshot(f"review:{uid}:{name}", data, data_date=span[1], source_meta={"kind": "review", "version": 1})
    return data


@app.get("/web/api/review")
@web_login_required
def web_api_review(uid):
    """一期回顧的資料。第一次要抓收盤價，超過 15 秒先回 retry，畫面會再來拿。"""
    import review_show
    headers = {"Cache-Control": "private, no-store"}
    name = str(request.args.get("id") or "")
    parsed = review_show.parse(name)
    if not parsed or parsed[1] > taiwan_today():
        return jsonify({"data": None, "note": "沒有這一份回顧。"}), 404, headers
    saved = _load_shared_data_snapshot(f"review:{uid}:{name}", max_age_seconds=_REVIEW_MAX_AGE)
    if saved and isinstance(saved.get("payload"), dict):
        return jsonify({"data": saved["payload"]}), 200, headers
    key = (uid, name)
    with _REVIEW_BUILDS_LOCK:
        for old in [k for k, job in _REVIEW_BUILDS.items() if job[0].is_set() and time.monotonic() - job[2] > 600]:
            _REVIEW_BUILDS.pop(old, None)
        job = _REVIEW_BUILDS.get(key)
        mine = job is None
        if mine:
            job = _REVIEW_BUILDS[key] = [threading.Event(), None, time.monotonic()]

    def run():
        try:
            job[1] = {"data": _build_review(uid, name)}
        except Exception as exc:
            print(f"⚠️ 回顧計算失敗 {name}：{type(exc).__name__}: {exc}", flush=True)
        finally:
            job[2] = time.monotonic()
            job[0].set()

    if mine:
        _refresh_in_thread(run)
    if not job[0].wait(15):
        return jsonify({"data": None, "retry": True}), 200, headers
    if job[1] is None:
        with _REVIEW_BUILDS_LOCK:
            _REVIEW_BUILDS.pop(key, None)
        return jsonify({"data": None, "note": "現在讀不到資料，等一下再試。"}), 200, headers
    return jsonify(job[1] if job[1]["data"] else {"data": None, "note": "這段時間沒有足夠的組合紀錄。"}), 200, headers


@app.route("/web/api/review/due", methods=["GET", "POST"])
@web_login_required
def web_api_review_due(uid):
    """打開 App 時問一次：有沒有剛結束、還沒看過的回顧。跳出來之後用 POST 記下來，換手機也不會再跳。

    還沒到時間或這支手機看過了，都不用查資料庫。
    """
    import review_show
    headers = {"Cache-Control": "private, no-store"}
    names = [name for name in str(request.values.get("seen") or "").split(",") if review_show.parse(name)][:9]
    seen_key = f"review_seen:{uid}"
    if request.method == "POST":
        # 只記現在會自動跳的那幾份；翻以前的回顧不用寫資料庫。
        names = [name for name in review_show.due(taiwan_now(), is_twse_trading_day) if name in names]
        if not names:
            return jsonify({"ok": True}), 200, headers
        saved = (_load_shared_data_snapshot(seen_key, max_age_seconds=_REVIEW_MAX_AGE) or {}).get("payload") or {}
        kept = list(dict.fromkeys(names + list(saved.get("ids") or [])))[:12]
        _save_shared_data_snapshot(seen_key, {"ids": kept}, data_date=taiwan_today(), source_meta={"kind": "review_seen"})
        return jsonify({"ok": True}), 200, headers
    now = taiwan_now()
    waiting = review_show.due(now, is_twse_trading_day, names)
    if waiting:
        saved = (_load_shared_data_snapshot(seen_key, max_age_seconds=_REVIEW_MAX_AGE) or {}).get("payload") or {}
        waiting = review_show.due(now, is_twse_trading_day, names + list(saved.get("ids") or []))
    if waiting:
        first, latest = _review_record_span(uid)

        def ready(name):
            _kind, start, end = review_show.parse(name)
            session = review_show.last_session(start, end, is_twse_trading_day)
            # 收盤後要等今天的組合紀錄存好；隔天還沒有就是那天沒有持股，用有的部分。
            return bool(first and first < session and latest >= (session if now.date() <= session + timedelta(days=1) else start))
        waiting = [name for name in waiting if ready(name)]
    return jsonify({"ids": waiting}), 200, headers


def _review_periods(uid):
    """這個人可以看的每一期，新的在前；最多往回 400 天。"""
    import review_show
    now, first = taiwan_now(), _review_record_span(uid)[0]
    if not first:
        return []
    return review_show.ended(now, is_twse_trading_day, max(first + timedelta(days=1), now.date() - timedelta(days=400)))


@app.get("/web/api/review/strips")
@web_login_required
def web_api_review_strips(uid):
    """「所有回顧」清單旁邊的小走勢和輸贏，一次算完全部。"""
    import review_show
    headers = {"Cache-Control": "private, no-store"}
    names = [name for _day, name in _review_periods(uid)]
    if not names:
        return jsonify({"strips": {}}), 200, headers
    try:
        _snapshots, points, rows = _review_daily(uid, min(review_show.parse(name)[1] for name in names))
        return jsonify({"strips": review_show.strips(points, rows, names)}), 200, headers
    except Exception as exc:
        print(f"⚠️ 回顧清單計算失敗：{type(exc).__name__}: {exc}", flush=True)
        return jsonify({"strips": {}}), 200, headers


@app.route("/web/review")
@web_login_required
def web_review(uid):
    import review_show
    rows = _review_periods(uid)
    response = make_response(respond_page("所有回顧", review_show.render_list(rows, is_twse_trading_day, request.args.get("open", "")), "portfolio"))
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.route("/web/calendar")
@web_login_required
def web_calendar(uid):
    """行事曆：美國數據、台股休市和自己的除權息，一次看一個月。"""
    import calendar_page
    today = taiwan_today()
    first = calendar_page.parse_month(request.args.get("m", ""), today)
    events = _my_calendar_events(uid, first, calendar_page.month_end(first))
    return respond_page("行事曆", calendar_page.render(first, events, today, lambda day: _twse_calendar_day_info(day)["open"]), nav_active="more")


def _my_calendar_events(user_id, start, end):
    """這段日子的大事，加上我手上股票的除權息；LINE 行事曆卡和網頁行事曆同一份。"""
    import exdividend
    events = _calendar_events_between(start, end)
    positions = _line_try("持股", lambda: merge_positions(get_positions(user_id)), []) if user_id else []
    schedule = _line_try("除權息", lambda: _exdiv_schedule(saved_first=True), []) if positions else []
    for item in exdividend.upcoming_for_positions(schedule or [], {str(p["code"]): p["shares"] for p in positions}, start, (end - start).days):
        events.append({"day": date.fromisoformat(item["ex_date"]), "time": "", "kind": "mine",
                       "title": f"{short_company_name(item['name'])} {exdividend.label(item)} {_line_dividend_text(item)}".strip()})
    return sorted(events, key=lambda event: (event["day"], event["time"]))
