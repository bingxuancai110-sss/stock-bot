"""波段、避雷、每月換清單與自選股群組。"""
import caution
import hashlib
import price_limits
import re
import requests
import revenue_feed
import time
from background_jobs import _background_work_memory_safe, run_in_background
from company_stores import _latest_close_day
from datetime import timedelta
from db_core import get_db_connection, release_db_connection
from flask import jsonify, request
from page_caches import _web_fragment_cache_clear
from push_pages import _push_monthly_news, _push_swing_news
from pick_records import save_picks_once
from review_store import _workbench_json_response
from stock_pages import _STOCK_CODE, _resolve_stock_query, _stock_detail_css
from stock_quotes import get_industry_map, industry_name, is_financial, short_company_name, stock_display_name
from tw_calendar import is_twse_trading_day, taiwan_now
from user_accounts import current_web_csrf_token, valid_web_csrf
from watch_tags import _CAUTION_CACHE, _SwingStore, _caution_flags, _watch_run
from web_app import app, web_login_required



def _module_mark(*modules):
    """程式檔內容的指紋：改了算法重新部署就會不同，今天的結果要重算。"""
    digest = hashlib.sha256()
    for module in modules:
        with open(module.__file__, "rb") as source:
            digest.update(source.read())
    return digest.hexdigest()[:12]

_SWING_JOB = {"at": 0.0, "done": ""}


def _queue_swing_list(now):
    """收盤後更新波段清單；第一次上線每次補幾天，直到 61 天湊齊。"""
    import swing_list
    day = now.date()
    if (now.hour, now.minute) < (15, 30):
        day -= timedelta(days=1)
    for _ in range(20):
        if is_twse_trading_day(day):
            break
        day -= timedelta(days=1)
    key = day.strftime("%Y%m%d")
    if _SWING_JOB["done"] == key or time.time() - _SWING_JOB["at"] < 240:
        return
    if not _background_work_memory_safe(reserve_mb=60, label="波段選股"):
        return
    _SWING_JOB["at"] = time.time()

    def job():
        store = _SwingStore()
        before = store.load(swing_list.STATE_KEY) or {}
        mark = _module_mark(swing_list)
        if before.get("done") == [key, mark]:
            _SWING_JOB["done"] = key  # 今天的已經算好，重新部署不必再讀一次每天的收盤
            return "波段清單 今天已算好"
        told = {(n["day"], n["event_key"]) for n in before.get("news") or []}
        state = swing_list.update(before, now.replace(tzinfo=None), store, requests, is_trading_day=is_twse_trading_day)
        finished = bool(state.get("books") and state.get("applied") == key)
        state["done"] = [key, mark] if finished else None
        store.save(swing_list.STATE_KEY, state)
        _push_swing_news([n for n in state.get("news") or [] if (n["day"], n["event_key"]) not in told])
        if finished:
            _SWING_JOB["done"] = key
        books = state.get("books") or {}
        held = "/".join(str(len(b["holdings"])) for b in books.values())
        return f"波段清單 {state.get('collected')} 天、持有 {held or 0} 檔"

    run_in_background("波段清單", job)

_STRENGTH_DONE_KEY = "strength_list:done"

_STRENGTH_JOB = {"at": 0.0, "done": ""}


def _queue_strength_list():
    """波段把今天的收盤存好後，排雷達的強勢名次，並把前幾名記進成效。"""
    import monthly_list
    import strength_list
    import swing_list
    from industry_map import base_catalogue
    day = _SWING_JOB["done"]
    if not day or _STRENGTH_JOB["done"] == day or time.time() - _STRENGTH_JOB["at"] < 240:
        return
    if not _background_work_memory_safe(reserve_mb=60, label="雷達排名"):
        return
    _STRENGTH_JOB["at"] = time.time()

    def job():
        store, mark = _SwingStore(), _module_mark(strength_list)
        board = store.load(strength_list.BOARD_KEY)
        if store.load(_STRENGTH_DONE_KEY) == [day, mark]:
            _STRENGTH_JOB["done"] = day
            return "雷達 今天已排好"
        industries = get_industry_map() or {}
        back = (store.load(monthly_list.STATE_KEY) or {}).get("back") or []
        days = sorted(set(back) | set((store.load(swing_list.STATE_KEY) or {}).get("days") or []))
        state, board, note = strength_list.update(store.load(strength_list.STATE_KEY), board, days, store,
                                                  lambda code: industry_name(industries[code]) if industries.get(code) else "其他", base_catalogue())
        if not board:
            return note
        store.save(strength_list.STATE_KEY, state)
        store.save(strength_list.BOARD_KEY, board)
        if save_picks_once("radar", [{key: row[key] for key in ("code", "name", "industry", "close")}
                                    for row in board["rows"][:strength_list.RECORD]], strength_list.board_date(board)):
            store.save(_STRENGTH_DONE_KEY, [day, mark])
            _STRENGTH_JOB["done"] = day
        return note

    run_in_background("雷達排名", job)


_CAUTION_DONE_KEY = "caution:done"

_CAUTION_JOB = {"at": 0.0, "done": ""}


def _queue_caution():
    """波段把今天的收盤存好後，接著更新避雷標示；第一次要分好幾輪補滿一年股價。"""
    import swing_list
    day = _SWING_JOB["done"]
    if not day or _CAUTION_JOB["done"] == day or time.time() - _CAUTION_JOB["at"] < 240:
        return
    if not _background_work_memory_safe(reserve_mb=60, label="避雷"):
        return
    _CAUTION_JOB["at"] = time.time()

    def job():
        store, mark = _SwingStore(), _module_mark(caution, swing_list)
        finished = store.load(_CAUTION_DONE_KEY) == [day, mark]
        done, note = (True, "避雷 今天已算好") if finished else caution.run(
            store, requests, _revenue_growth, _financial_codes, is_trading_day=is_twse_trading_day)
        if done and not finished:
            store.save(_CAUTION_DONE_KEY, [day, mark])
        if done:
            _CAUTION_JOB["done"] = day
            _CAUTION_CACHE["at"] = 0.0
        return note

    run_in_background("避雷", job)

_REVENUE_JOB = {"at": 0.0}


def _queue_revenue_feed(now):
    """月初開始追上個月營收公布到哪，缺誰記下來；選股日晚上由「每月換」自己每幾分鐘抓一次。"""
    import swing_list
    today, month = now.date(), revenue_feed.previous_month(now.date())
    last = revenue_feed.deadline(month, is_twse_trading_day)
    if today > last + timedelta(days=3):
        return
    wait = 3 * 3600 if today.day < revenue_feed.DUE_DAY else 1800 if today == last and now.hour >= 17 else 3600
    if time.time() - _REVENUE_JOB["at"] < wait or not _background_work_memory_safe(reserve_mb=30, label="月營收進度"):
        return
    _REVENUE_JOB["at"] = time.time()

    def job():
        store, clock = _SwingStore(), now.replace(tzinfo=None)
        status = store.load(revenue_feed.STATUS_KEY) or {}
        if status.get("month") == month and status["at"] and not status["n"]:
            return f"月營收 {month} 已經到齊"
        days = (store.load(swing_list.STATE_KEY) or {}).get("days") or []
        if not days:
            return "月營收進度 等波段資料"
        saved = revenue_feed.refresh(month, store, requests, clock, gap=wait - 600)
        status = revenue_feed.survey(saved, store.load(swing_list.day_key(days[-1]))["r"])
        store.save(revenue_feed.STATUS_KEY, status)
        return (f"月營收 {month} 已公布 {status['total'] - status['n']}/{status['total']} 家，缺 {status['n']} 家"
                + ("" if saved["ok"] == saved["at"] else "（這次沒抓成功）"))

    run_in_background("月營收進度", job)


_REFILL_JOB = {"at": 0.0, "day": ""}


def _queue_revenue_refill(now):
    """新上市櫃的公司，上市前存的舊月份沒有它們；慢慢回補，補完一天只看一次。"""
    import monthly_list
    import swing_list
    day = _SWING_JOB["done"]
    if now.hour >= 20:          # 晚上留給選股抓最新月份，免得互相害對方被擋
        return
    if not day or _REFILL_JOB["day"] == day or time.time() - _REFILL_JOB["at"] < 900:
        return
    if not _background_work_memory_safe(reserve_mb=60, label="營收回補"):
        return
    _REFILL_JOB["at"] = time.time()

    def job():
        store = _SwingStore()
        table, rows = store.load(monthly_list.REV_KEY), store.load(swing_list.day_key(day))
        if not table or not rows:
            _REFILL_JOB["day"] = day
            return "營收回補 還沒有資料"
        before = dict(table.get("none") or {})
        fetched = monthly_list.refill(table, monthly_list._months_back(day, monthly_list.REV_MONTHS),
                                      revenue_feed.expected(rows["r"]), requests)
        if fetched or table["none"] != before:
            store.save(monthly_list.REV_KEY, table)
        else:
            _REFILL_JOB["day"] = day
        return f"營收回補 重抓 {fetched} 個月"

    run_in_background("營收回補", job)


_MONTHLY_JOB = {"at": 0.0, "done": "", "reminded": ""}


def _queue_monthly_list(now):
    """避雷更新完後，接著走「每月換」今天的帳；選股日要等到晚上才選。"""
    import monthly_list
    day = _CAUTION_JOB["done"]
    if not day or _MONTHLY_JOB["done"] == day or time.time() - _MONTHLY_JOB["at"] < 240:
        return
    if not _background_work_memory_safe(reserve_mb=80, label="每月換"):
        return
    _MONTHLY_JOB["at"] = time.time()

    def job():
        store = _SwingStore()
        before = store.load(monthly_list.STATE_KEY) or {}
        if before.get("done") == day:
            _MONTHLY_JOB["done"] = day
            return "每月換 今天已算好"
        told = {(n["day"], n["event_key"]) for n in before.get("news") or []}
        state, done, note = monthly_list.update(before, now.replace(tzinfo=None), store, requests, is_trading_day=is_twse_trading_day)
        state["done"] = day if done else None
        # 隔天早上才選好：這一則就是開盤前的提醒，8:30 不再推一次
        morning = now.strftime("%Y%m%d") > day and is_twse_trading_day(now.date())
        if done and morning:
            state["reminded"] = now.strftime("%Y%m%d")
        store.save(monthly_list.STATE_KEY, state)
        _push_monthly_news([n for n in state.get("news") or [] if (n["day"], n["event_key"]) not in told], morning)
        if done:
            _MONTHLY_JOB["done"] = day
        return note

    run_in_background("每月換", job)


def _queue_monthly_reminder(now):
    """選股隔天開盤前再提醒一次要賣要買什麼。"""
    import monthly_list
    today = now.strftime("%Y%m%d")
    if not (8, 30) <= (now.hour, now.minute) < (9, 0) or _MONTHLY_JOB["reminded"] == today or not is_twse_trading_day(now.date()):
        return
    _MONTHLY_JOB["reminded"] = today
    store = _SwingStore()
    state = store.load(monthly_list.STATE_KEY)
    news = monthly_list.pending_news(state)
    if not news or state.get("reminded") == today:
        return
    state["reminded"] = today
    store.save(monthly_list.STATE_KEY, state)
    _push_monthly_news(news, morning=True)


def _revenue_growth(periods):
    """{期別: {代號: 單月年增%}}，讀已存的月營收。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT period, code, yoy_pct FROM revenue_history WHERE period = ANY(%s) AND yoy_pct IS NOT NULL", (periods,))
        out = {}
        for period, code, growth in cur.fetchall():
            out.setdefault(str(period), {})[code] = float(growth)
        conn.rollback()
        cur.close()
        return out
    finally:
        release_db_connection(conn)


def _financial_codes():
    industries = get_industry_map() or {}
    if not industries:
        raise RuntimeError("產業別還沒載入")
    return {code for code in industries if is_financial(code, industries)}


def _swing_flows(codes, days=20):
    """這幾檔近 20 個交易日的法人買賣超（張），由舊到新；讀不到就不畫圖，不擋整頁。"""
    if not codes:
        return {}
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT h.code, h.trade_date, h.foreign_net_lots, h.trust_net_lots, h.dealer_net_lots
            FROM unnest(%s::text[]) AS wanted(code)
            CROSS JOIN LATERAL (
                SELECT * FROM inst_history WHERE code = wanted.code ORDER BY trade_date DESC LIMIT %s
            ) h ORDER BY h.code, h.trade_date""", (codes, days))
        rows = cursor.fetchall()
        conn.rollback()
        cursor.close()
    except Exception as exc:
        print(f"⚠️ 波段清單讀取法人買賣失敗：{type(exc).__name__}", flush=True)
        return {}
    finally:
        if conn is not None:
            release_db_connection(conn)
    flows = {code: [] for code in codes}
    for code, day, *net in rows:
        flows.setdefault(code, []).append((day.strftime("%Y%m%d"), *(v or 0 for v in net)))
    return flows


def _watch_buttons(uid, state, monthly):
    """波段頁每份名單下面的「一鍵匯入自選股」：({檔數: 按鈕}, 每月換的按鈕)。"""
    import watch_groups
    try:
        mine = {group["id"]: group for group in _watch_run(lambda cur: watch_groups.groups(cur, str(uid)))}
    except Exception as exc:
        print(f"⚠️ 自選股群組讀不到：{type(exc).__name__}", flush=True)
        return {}, ""
    return ({size: watch_groups.button("week", size, state, mine.get("week")) for size in watch_groups.SIZES["week"]},
            watch_groups.button("month", watch_groups.SIZES["month"][0], monthly, mine.get("month")))


def _watch_payload(uid):
    """自選股那一面：群組、名次、哪些手上有，加上最近收盤價。"""
    import monthly_list
    import swing_list
    import watch_groups
    store = _SwingStore()
    states = {"week": store.load(swing_list.STATE_KEY), "month": store.load(monthly_list.STATE_KEY)}
    data = _watch_run(lambda cur: watch_groups.view(cur, str(uid), states))
    day, rows = _latest_close_day()
    codes = dict.fromkeys(data["all"] + [code for group in data["groups"] for code in group["come"] + group["leave"]])
    stocks = {}
    for code in codes:
        row = rows.get(code) or {}
        close, change = row.get("close"), row.get("change") or 0
        name = row.get("name") or stock_display_name(code)
        pct = change / (close - change) * 100 if close and close != change else None
        stocks[code] = {"n": short_company_name(name) if name else code, "p": close, "t": pct,
                        "lim": price_limits.state(close, pct, code) if close and pct is not None else ""}
    return {"ok": True, "day": f"{day.month}/{day.day}" if day else "", "stocks": stocks, "csrf": current_web_csrf_token(), **data}


@app.route("/web/api/watch", methods=["GET", "POST"])
@web_login_required
def web_watch_groups(uid):
    """持股頁「自選股」：讀清單、一鍵匯入、管理群組。改完直接回最新的清單。"""
    import monthly_list
    import swing_list
    import watch_groups
    if request.method == "GET":
        return _workbench_json_response(_watch_payload(uid))
    if not valid_web_csrf(uid):
        return jsonify(ok=False, note="安全驗證已過期，請重新整理"), 403
    form, me = request.form, str(uid)
    action, group_id = form.get("action"), str(form.get("id") or "")
    codes = {key: [c for c in dict.fromkeys(form.get(key, "").split(",")) if _STOCK_CODE.fullmatch(c)][:watch_groups.MAX_STOCKS]
             for key in ("put", "drop")}
    made = group_id
    try:
        if action == "import":
            source, size = str(form.get("source") or ""), form.get("size", type=int)
            if source not in watch_groups.NAMES:
                raise watch_groups.Refused("找不到這份名單")
            state = _SwingStore().load(swing_list.STATE_KEY if source == "week" else monthly_list.STATE_KEY)
            made = _watch_run(lambda cur: watch_groups.do_import(cur, me, source, size, state))
        elif action == "save":
            made = _watch_run(lambda cur: watch_groups.do_save(cur, me, group_id, form.get("name"), codes["put"], codes["drop"]))
        elif action == "add":
            code = _resolve_stock_query(str(form.get("q") or "")[:40])
            if not code or not _STOCK_CODE.fullmatch(code):
                raise watch_groups.Refused("找不到這檔，改用股票代號試試")
            _watch_run(lambda cur: watch_groups.do_add(cur, me, group_id, code))
        elif action == "remove":
            _watch_run(lambda cur: watch_groups.do_remove(cur, me, codes["drop"]))
        elif action == "delete":
            _watch_run(lambda cur: watch_groups.do_delete(cur, me, group_id))
            made = ""
        elif action == "newtag":
            made = _watch_run(lambda cur: watch_groups.new_tag(cur, me, form.get("name")))
        elif action == "tag":
            picked, tag = form.get("code", "").split(",")[:watch_groups.MAX_STOCKS], str(form.get("tag") or "")
            if not all(_STOCK_CODE.fullmatch(code) for code in picked):
                return jsonify(ok=False), 400
            _watch_run(lambda cur: [watch_groups.set_tag(cur, me, code, tag) for code in dict.fromkeys(picked)])
            for page in ("positions", "positions-fast"):
                _web_fragment_cache_clear(page, uid)
            return jsonify(ok=True)
        else:
            return jsonify(ok=False), 400
    except watch_groups.Refused as reason:
        return jsonify(ok=False, note=str(reason)), 409
    for page in ("positions", "positions-fast"):
        _web_fragment_cache_clear(page, uid)
    if action == "newtag" or (action == "import" and form.get("brief") == "1"):
        return jsonify(ok=True, id=made)
    return _workbench_json_response({**_watch_payload(uid), "made": made})


@app.get("/web/api/workbench/swing")
@web_login_required
def web_workbench_swing(uid):
    """選股台「波段」分頁：只讀已算好的名單，不在請求裡計算。"""
    import monthly_list
    import swing_list
    import watch_groups
    store = _SwingStore()
    state, monthly = store.load(swing_list.STATE_KEY), store.load(monthly_list.STATE_KEY)
    foots, month_foot = _watch_buttons(uid, state, monthly)
    chart_css = _stock_detail_css().replace("#sp-detail", "#swing-list")
    now, times, until = taiwan_now(), (), None
    if state and state.get("books"):
        times, until = swing_list.schedule(state, now.replace(tzinfo=None), is_twse_trading_day)
        until = max(int((until - now.replace(tzinfo=None)).total_seconds()), 60)
    return _workbench_json_response({"ok": True, "fresh_seconds": until or 120, "html": f"<style>{chart_css}</style>"
                                    + swing_list.render_page_body(
                                        state, times, monthly_list.render_panel(monthly, now.date(), is_twse_trading_day, month_foot,
                                                                  store.load(revenue_feed.STATUS_KEY)),
                                        monthly_list.CSS + watch_groups.BUTTON_CSS, foots)})


@app.get("/web/api/workbench/strength")
@web_login_required
def web_workbench_strength(uid):
    """選股台「雷達」分頁：只讀已排好的名次，不在請求裡計算。"""
    import strength_list
    from industry_map import base_catalogue
    board = _SwingStore().load(strength_list.BOARD_KEY)
    found = {code: caution.list_field(row) for code, row in _caution_flags().items()} if board else {}
    now = taiwan_now()
    waiting = not board or (is_twse_trading_day(now.date()) and (now.hour, now.minute) >= (15, 30)
                            and board["day"] < now.strftime("%Y%m%d"))
    chart_css = _stock_detail_css().replace("#sp-detail", "#swing-list")
    return _workbench_json_response({"ok": True, "fresh_seconds": 120 if waiting else 900, "html": f"<style>{chart_css}</style>"
                                    + strength_list.render(board, {code: field["text"] for code, field in found.items() if field},
                                                           strength_list.concept_groups(board, base_catalogue()) if board else ())})


@app.get("/web/api/workbench/swing-flow")
@web_login_required
def web_workbench_swing_flow(uid):
    """點開一檔才讀的法人近 20 天買賣超。"""
    import swing_list
    code = str(request.args.get("code") or "")
    if not re.fullmatch(r"\d{4}", code):
        return jsonify(ok=False), 400
    rows = _swing_flows([code]).get(code)
    if rows is None:
        return jsonify(ok=False), 503
    return _workbench_json_response({"ok": True, "html": swing_list.flow_card(rows)})
