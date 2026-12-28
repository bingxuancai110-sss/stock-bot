"""今日頁卡片：大盤多空、籌碼泡泡、早報氣球、自選盯盤。"""
import daily_gaps
import hashlib
import price_limits
import requests
import threading
import time
from company_stores import _chip_store, _company_event_store, _inst_rows, _issued_shares, _latest_close_rows
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from flask import jsonify, make_response
from futures_snapshot import _futures_live_or_snapshot
from institutional_flows import _HotRankDayStore, _refresh_in_thread
from market_index import _market_date_matches, fetch_taiex_summary
from positions_store import get_positions, merge_positions
from price_history import _daily_bars, saved_after_last_close
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_news import _morning_macro_news, _valid_news_uri
from stock_quotes import _note_yahoo_refusal, get_market_map
from tw_calendar import TW_TZ, is_twse_trading_day, taiwan_now, taiwan_today
from user_accounts import _stock_name_for_digest
from web_app import app, web_login_required
from world_quotes import BRIEF_INDICES, BRIEF_MACRO, BRIEF_STOCKS, _QUOTE_DATES, fetch_quotes_bulk



def _bar_rows(stock):
    """[(日期, 收盤, 成交股數)]，由舊到新。"""
    rows = []
    for day, close, volume in zip(*((stock or {}).get(key) or [] for key in ("close_dates", "closes", "volumes"))):
        try:
            if close:
                rows.append((date.fromisoformat(str(day)[:10]), float(close), float(volume or 0)))
        except ValueError:
            continue
    return rows


def _fetch_recent_closes(codes, span="3mo", volume=False):
    """{代號: [(日期, 收盤), …]}，預設近三個月日線；給個股清單和持股頁的判讀用。
    volume=True 時每筆多帶成交股數。

    get_realtime_stocks_bulk 每檔都重新建立連線、還算整套技術欄位；正式站主機只有
    一點點 CPU，40 檔要 20–70 秒，同時點開的 K 線也被拖住。這裡共用連線、只取收盤。
    （Yahoo 的批次 spark 端點更省，但偶爾漏掉某幾天，離月線會算錯，所以不用。）
    """
    markets = get_market_map() or {}
    with requests.Session() as session:
        session.headers["User-Agent"] = "Mozilla/5.0"

        def fetch(code):
            market = str(markets.get(code) or "")
            suffixes = (".TW",) if market == "上市" else (".TWO",) if market == "上櫃" else (".TW", ".TWO")
            for suffix in suffixes:
                try:
                    response = session.get(
                        "https://query1.finance.yahoo.com/v8/finance/chart/%s%s" % (code, suffix),
                        params={"range": span, "interval": "1d"}, timeout=8)
                    _note_yahoo_refusal(response)
                    chart = response.json()["chart"]["result"][0]
                    quote = chart["indicators"]["quote"][0]
                    filled = {**daily_gaps.fill(code, code + suffix, chart["timestamp"], quote["close"], taiwan_today(), session.get),
                              **daily_gaps.last_session(chart.get("meta") or {}, chart["timestamp"], quote, taiwan_today())}
                    rows = [(datetime.fromtimestamp(ts, TW_TZ).date(), close, vol) for ts, close, vol in
                            zip(chart["timestamp"], quote["close"], quote["volume"])]
                    rows = [(day, filled[day][0], filled[day][3]) if close is None and day in filled else (day, close, vol)
                            for day, close, vol in rows]
                    rows = [(day, float(close), float(vol or 0)) for day, close, vol in rows if close]
                    return rows if volume else [row[:2] for row in rows]
                except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
                    continue
            return []

        with ThreadPoolExecutor(max_workers=3) as pool:
            return dict(zip(codes, pool.map(fetch, codes)))

_HOME_WATCH_CACHE = {}

_HOME_WATCH_RUNNING = set()

_HOME_WATCH_LOCK = threading.Lock()

_HOME_WATCH_FRESH_SECONDS = 300

_HOME_WATCH_STALE_SECONDS = 1800  # 盤中超過半小時，和現在股價有關的提醒就不再顯示，等重算；收盤後算的可以用到下次開盤

_HOME_WATCH_KEEP_SECONDS = 4 * 86400  # 更舊的連支撐壓力也不拿出來

_HOME_WATCH_SETTLED = (20, 0)  # 這時日線和法人都到齊了，之後到開盤前不用再算


def _build_home_watch(uid, positions, codes, key):
    """算一次支撐壓力和「要注意」，放進記憶體並存一份給重啟後用。"""
    import home_watch

    def load(code):
        try:
            stock = _daily_bars().get(code) or {}
            rows = zip(*(stock.get(field) or [] for field in ("close_dates", "closes", "highs", "lows")))
            return code, home_watch.levels([row for row in rows if all(row[1:])])
        except Exception as exc:
            print(f"⚠️ 今日頁支撐壓力失敗 {code}: {type(exc).__name__}", flush=True)
            return code, None

    with ThreadPoolExecutor(max_workers=3) as pool:
        levels = {code: found for code, found in pool.map(load, codes) if found}
    foreign = {}
    if codes:
        for code, day, _name, lots, _trust in sorted(_inst_rows(days=25, codes=codes), key=lambda row: str(row[1])):
            foreign.setdefault(str(code), []).append(lots)
    names = {str(p.get("code")): p.get("name") for p in positions}

    def limit(code):
        closes = (_daily_bars().get(code) or {}).get("closes") or []
        if len(closes) < 2 or not closes[-1] or not closes[-2]:
            return ""
        return price_limits.state(closes[-1], (closes[-1] / closes[-2] - 1) * 100, code)

    stocks = [{"code": code, "name": names.get(code) or _stock_name_for_digest(code), "levels": levels.get(code),
               "weight": (levels.get(code) or {}).get("close", 0) * float(next(p["shares"] for p in positions if str(p.get("code")) == code) or 0),
               "streak": home_watch.streak(foreign.get(code) or []), "limit": limit(code)} for code in codes]
    payload = {"ok": True, "notes": home_watch.notes(stocks),
               "levels": {code: [found["support"], found["resistance"]] for code, found in levels.items()}}
    if len(_HOME_WATCH_CACHE) > 200:
        _HOME_WATCH_CACHE.clear()
    if levels:
        now = time.time()
        _HOME_WATCH_CACHE[key] = (now, payload)
        try:
            _save_shared_data_snapshot(f"home_watch:{uid}", {
                "codes": list(key[0]), "day": key[1].isoformat(), "at": now, "result": payload}, data_date=key[1])
        except Exception as exc:
            print(f"⚠️ 今日頁支撐壓力存檔失敗: {type(exc).__name__}", flush=True)
    return payload


def _refresh_home_watch(uid, positions, codes, key):
    """背景重算；同一份同時只跑一個。"""
    with _HOME_WATCH_LOCK:
        if key in _HOME_WATCH_RUNNING:
            return
        _HOME_WATCH_RUNNING.add(key)

    def run():
        try:
            _build_home_watch(uid, positions, codes, key)
        except Exception as exc:
            print(f"⚠️ 今日頁支撐壓力背景更新失敗: {type(exc).__name__}", flush=True)
        finally:
            with _HOME_WATCH_LOCK:
                _HOME_WATCH_RUNNING.discard(key)

    threading.Thread(target=run, daemon=True).start()


def _saved_home_watch(uid, key):
    try:
        saved = (_load_shared_data_snapshot(f"home_watch:{uid}", 14 * 86400) or {}).get("payload") or {}
        if saved.get("codes") == list(key[0]):
            return float(saved["at"]), saved["result"]
    except Exception as exc:
        print(f"⚠️ 今日頁支撐壓力讀取上次內容失敗: {type(exc).__name__}", flush=True)
    return None


def _home_watch_view(hit):
    """上一份現在可以怎麼給網頁看；不夠新就帶 pending 和資料時間，沒有就回 None。

    盤中超過半小時的，跌破、離支撐、漲跌停可能已經不對，先拿掉；隔天的連外資連買賣也拿掉。
    """
    import home_watch
    if not hit:
        return None
    at, result = hit
    age = time.time() - at
    if age < _HOME_WATCH_FRESH_SECONDS or saved_after_last_close(at):
        return result
    if age >= _HOME_WATCH_KEEP_SECONDS:
        return None
    made = datetime.fromtimestamp(at, TW_TZ)
    today = made.date() == taiwan_today()
    view = {**result, "pending": True, "as_of": f"{made:%H:%M}" if today else f"{made.month}/{made.day} {made:%H:%M}"}
    if age >= _HOME_WATCH_STALE_SECONDS or not today:
        view["notes"] = home_watch.without_prices(result.get("notes")) if today else []
    return view


def _home_watch_payload(uid, positions, wait=True):
    """支撐壓力和「要注意」：有五分鐘內的就用，舊一點的先用、背景重算；LINE 持股卡也用這份。

    wait=False（網頁）：不管多舊都不讓畫面等，先給上一份能看的部分，算好再由畫面來拿。
    """
    codes = [str(p.get("code") or "").strip() for p in positions if p.get("code")][:40]
    key = (tuple(sorted(codes)), taiwan_today())
    hit = _HOME_WATCH_CACHE.get(key)
    if not hit and codes:
        hit = _saved_home_watch(uid, key)
        if hit:
            _HOME_WATCH_CACHE[key] = hit
    age = time.time() - hit[0] if hit else None
    if hit and (age < _HOME_WATCH_FRESH_SECONDS or saved_after_last_close(hit[0], _HOME_WATCH_SETTLED)):
        return hit[1]
    if hit and (age < _HOME_WATCH_STALE_SECONDS or saved_after_last_close(hit[0])):
        _refresh_home_watch(uid, positions, codes, key)
        return hit[1] if wait else _home_watch_view(hit)
    if wait or not codes:
        return _build_home_watch(uid, positions, codes, key)
    _refresh_home_watch(uid, positions, codes, key)
    return _home_watch_view(hit) or {"ok": True, "notes": [], "levels": {}, "pending": True}


@app.route("/web/api/home-watch")
@web_login_required
def web_home_watch(uid):
    """今日頁的支撐壓力和「要注意」；頁面先出來，這份隨後補上。"""
    payload = _home_watch_payload(uid, merge_positions(get_positions(uid)), wait=False)
    return jsonify(payload), 200, {"Cache-Control": "private, no-store" if payload.get("pending") else "private, max-age=60"}

_MARKET_PULSE_CACHE = {"at": 0.0, "html": None}

_MARKET_PULSE_LOCK = threading.Lock()

_MARKET_PULSE_REFRESH_LOCK = threading.Lock()


def _market_pulse_ttl():
    now = taiwan_now()
    return 60 if now.weekday() < 5 and 9 <= now.hour < 14 else 600


def _market_pulse_saved_key():
    """版面程式改過就換一把鑰匙，不會把舊版面的 HTML 拿出來用。"""
    import market_pulse
    with open(market_pulse.__file__, "rb") as source:
        version = hashlib.sha256(source.read()).hexdigest()[:8]
    return f"home_card:pulse:{version}"


def _restore_market_pulse():
    """剛重啟記憶體是空的：上次存的那份如果是最近一次收盤後做的，就先拿來用。"""
    with _MARKET_PULSE_LOCK:
        if _MARKET_PULSE_CACHE["html"] is not None:
            return
    try:
        saved = (_load_shared_data_snapshot(_market_pulse_saved_key(), 14 * 86400) or {}).get("payload") or {}
        html_, at = saved.get("html"), float(saved.get("at") or 0)
        if not html_ or not saved_after_last_close(at):
            return
    except Exception as exc:
        print("⚠️ 大盤多空讀取上次內容失敗：%s" % type(exc).__name__, flush=True)
        return
    with _MARKET_PULSE_LOCK:
        if _MARKET_PULSE_CACHE["html"] is None:
            _MARKET_PULSE_CACHE.update(at=at, html=html_)


def _refresh_market_pulse(wait=False):
    """重新整理大盤多空卡（同時只跑一份）；失敗時保留舊內容。回傳是否成功。

    wait=True：別人正在建就等它建完（瀏覽器補抓時用，不要直接回「讀不到」）。
    讀不到資料（空卡）不寫進快取，下次再試。"""
    if not _MARKET_PULSE_REFRESH_LOCK.acquire(blocking=bool(wait)):
        return False
    try:
        if wait:
            with _MARKET_PULSE_LOCK:
                if _MARKET_PULSE_CACHE["html"] is not None and time.time() - _MARKET_PULSE_CACHE["at"] < 30:
                    return True
        html_ = _build_market_pulse_html()
        if "mp2-empty" in html_ and "mp2-top" not in html_ and len(html_) < 400:
            return False
        with _MARKET_PULSE_LOCK:
            _MARKET_PULSE_CACHE.update(at=time.time(), html=html_)
        if html_:
            try:
                _save_shared_data_snapshot(_market_pulse_saved_key(), {"html": html_, "at": time.time()},
                                           data_date=taiwan_today())
            except Exception as exc:
                print("⚠️ 大盤多空存檔失敗：%s" % type(exc).__name__, flush=True)
        return True
    except Exception as exc:
        print("⚠️ 大盤多空整理失敗：%s" % type(exc).__name__, flush=True)
        return False
    finally:
        _MARKET_PULSE_REFRESH_LOCK.release()


def _refresh_market_pulse_if_stale():
    """延後執行的更新：等的這段時間裡別人已經更新過就不重做。"""
    with _MARKET_PULSE_LOCK:
        at = _MARKET_PULSE_CACHE["at"]
    return time.time() - at > _market_pulse_ttl() and _refresh_market_pulse()


def _market_pulse_placeholder():
    """首頁大盤多空：伺服器有現成快取就直接嵌進頁面（進來就是好的），過期則背景更新。"""
    import market_pulse
    _restore_market_pulse()
    with _MARKET_PULSE_LOCK:
        html_, at = _MARKET_PULSE_CACHE["html"], _MARKET_PULSE_CACHE["at"]
    if html_ is None:
        _refresh_in_thread(_refresh_market_pulse)
        return market_pulse.placeholder_html()
    if time.time() - at > _market_pulse_ttl():
        if saved_after_last_close(at):
            _refresh_in_thread(_refresh_market_pulse_if_stale, delay=15)
        else:
            _refresh_in_thread(_refresh_market_pulse)
    if html_ == "":
        return ""
    return market_pulse.placeholder_html(html_, built_at=at)


def _build_market_pulse_html():
    """大盤多空卡內容：只讀公開資料，失敗的項目就不顯示。"""
    import hot_rank
    import market_pulse
    now = taiwan_now()
    taiex = fetch_taiex_summary() or {}
    trading_today = _market_date_matches(taiex.get("date"), now.date())
    # 收盤前收盤資料一定還沒齊、整張卡不顯示：不要白抓一輪公開資料（免費主機要 10～20 秒）。
    if trading_today and now.weekday() < 5 and (9, 0) <= (now.hour, now.minute) < (13, 30):
        return ""
    naive_now = now.replace(tzinfo=None)
    store = _HotRankDayStore()
    board = market_pulse._cached("board", 600, lambda: hot_rank.get_board(naive_now, requests, store=store))
    days = hot_rank.collect_days(naive_now, requests, store, need=1)
    close_rows = days[0][1] if days else {}
    # 期交所約 15:00 公布當日三大法人；14～17 點縮短快取，新數字出來很快就換上。
    futures_ttl = 300 if now.weekday() < 5 and 14 <= now.hour < 17 else 1800
    futures = market_pulse._cached("futures", futures_ttl, lambda: _futures_live_or_snapshot(now.date()))
    fx = market_pulse._cached("fx", 300, lambda: market_pulse.fetch_usd_twd(requests))
    shares = _issued_shares()
    try:
        index_prev = float(str(taiex.get("previous_close") or "").replace(",", ""))
    except ValueError:
        index_prev = None
    label = (f"{int(days[0][0].month)}/{int(days[0][0].day)} 收盤" if days else "")
    today_text = now.date().isoformat()
    breadth_today = bool(board and str(board.get("day") or "")[:10] == today_text)
    futures_today = bool(futures and str(futures.get("day") or "").replace("/", "-")[:10] == today_text)
    # 開盤日 9:00 起，收盤資料（家數、外資期貨）齊全前整張卡先不出現；齊全後一起出現。
    # 15:30 後不再等（資料源延遲時照常顯示最新可得資料）；休市日照常顯示。
    in_session = (trading_today and now.weekday() < 5 and (9, 0) <= (now.hour, now.minute) < (15, 30)
                  and not (breadth_today and futures_today))
    if in_session:
        # 用戶決定：收盤資料（家數、外資期貨）齊全前整張卡先不出現，齊全後一起跳出來。
        return ""
    contributions = market_pulse.index_contributions(close_rows, shares, index_prev)
    import business_cycle
    cycle = market_pulse._cached("cycle", 43200, lambda: business_cycle.fetch_cycle(requests))
    return market_pulse.render(market_pulse.build_pulse(
        board, futures, fx, contributions, label, asof=now.strftime("%m/%d %H:%M:%S"), taiex=taiex, cycle=cycle))


@app.get("/web/api/market-pulse")
@web_login_required
def web_market_pulse(uid):
    _restore_market_pulse()
    with _MARKET_PULSE_LOCK:
        body, at = _MARKET_PULSE_CACHE["html"], _MARKET_PULSE_CACHE["at"]
    if body is None:
        _refresh_market_pulse(wait=True)
        with _MARKET_PULSE_LOCK:
            body = _MARKET_PULSE_CACHE["html"]
        if body is None:
            return make_response('<p class="mp2-empty">公開資料暫時讀不到，稍後再試。</p>', 200)
    elif time.time() - at > _market_pulse_ttl() and saved_after_last_close(at, (15, 30)):
        # 收盤資料已到齊，到開盤前只剩匯率會動：先給現成的，晚點在背景更新。
        _refresh_in_thread(_refresh_market_pulse_if_stale, delay=15)
    elif time.time() - at > _market_pulse_ttl():
        # 瀏覽器自己來要新的：等建完再回（約幾秒），不要回一份舊的又讓它多等一分鐘。
        _refresh_market_pulse(wait=True)
        with _MARKET_PULSE_LOCK:
            body = _MARKET_PULSE_CACHE["html"] or body
    response = make_response(body)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "private, no-store"
    return response

_MORNING_CACHE = {"at": 0.0, "html": None}

_MORNING_LOCK = threading.Lock()

_MORNING_REFRESH_LOCK = threading.Lock()

_MORNING_TTL = 900


def _morning_bubble_visible(now=None):
    """早報氣球只在開盤日 05:00–13:30（台北）出現；休市日由籌碼泡泡佔右下角。"""
    now = now or taiwan_now()
    try:
        if not is_twse_trading_day(now.date()):
            return False
    except Exception:
        if now.weekday() >= 5:
            return False
    return (5, 0) <= (now.hour, now.minute) < (13, 30)


def _morning_series_bulk(symbols):
    """近一個月日收盤 {代號: [(日期, 收盤)]}；抓不到的代號就沒有圖，不影響其他。"""
    def one(symbol):
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1mo&interval=1d"
            res = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"}).json()
            result = (res.get("chart") or {}).get("result") or []
            if not result:
                return symbol, []
            stamps = result[0].get("timestamp") or []
            closes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
            out = []
            for ts, value in zip(stamps, closes):
                if value is None:
                    continue
                day = datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y/%m/%d")
                if out and out[-1][0] == day:
                    out[-1] = (day, float(value))
                else:
                    out.append((day, float(value)))
            return symbol, out
        except Exception:
            return symbol, []

    with ThreadPoolExecutor(max_workers=min(8, len(symbols))) as ex:
        return dict(ex.map(one, symbols))


def _build_morning_focus(now):
    """早報「昨天資金動向（個股）」與重大訊息；每一項失敗就只是少一塊。"""
    import hot_rank
    import home_chips
    import market_pulse
    import morning_focus
    focus = {}
    naive_now = now.replace(tzinfo=None)
    board = market_pulse._cached("board", 600, lambda: hot_rank.get_board(naive_now, requests, store=_HotRankDayStore()))
    close_rows = _latest_close_rows()
    prices = {code: (row or {}).get("close") for code, row in close_rows.items() if (row or {}).get("close")}
    names = {code: (row or {}).get("name") for code, row in close_rows.items()}
    rank = {}
    if board:
        focus["day"] = board.get("day")
        focus["value"] = list(board.get("value") or [])[:5]
        rank = {i["code"]: n for n, i in enumerate(board.get("value") or [], 1)}
    rows = _inst_rows(days=12, with_dealer=True)
    day, buys, sells = morning_focus.inst_money_board(rows, prices, names)
    focus.update(inst_day=day, buys=buys, sells=sells)
    try:
        shares = _issued_shares()
        _lock_day, lock = home_chips.lock_board(rows, shares, prices=prices)
        focus["lock"] = (lock.get("all") or [])[:5]
    except Exception:
        focus["lock"] = []
    try:
        quotes = fetch_quotes_bulk([s for _l, s in BRIEF_STOCKS if s != "TSM"])
        focus["us"] = [(label, (quotes.get(sym) or (None, None))[1]) for label, sym in BRIEF_STOCKS if sym != "TSM"]
    except Exception:
        focus["us"] = []
    try:
        store = _company_event_store()
        values = sorted(((code, (row or {}).get("value") or 0) for code, row in (close_rows or {}).items()),
                        key=lambda kv: -kv[1])[:100]
        rank100 = {code: n for n, (code, _v) in enumerate(values, 1)}
        since = (now.date() - timedelta(days=3)).isoformat()
        focus["events"] = morning_focus.pick_events(
            list((store.get("events") or {}).values()), rank100, since)
        for ev in focus["events"]:
            ev.setdefault("name", names.get(ev.get("code")))
    except Exception:
        focus["events"] = []
    try:
        focus["news"] = [dict(item, link=_valid_news_uri(item.get("link"))) for item in _morning_macro_news()]
    except Exception:
        focus["news"] = []
    return focus


def _build_morning_bubble_html():
    """早報面板內容：只讀公開行情，失敗的項目就不顯示。"""
    import market_pulse
    import morning_brief
    symbols = [s for _l, s in BRIEF_INDICES] + [s for _l, s in BRIEF_MACRO] + ["TSM", "^TWII", "2330.TW"]
    raw = fetch_quotes_bulk(symbols)
    series = _morning_series_bulk(symbols)
    labels = {s: l for l, s in BRIEF_INDICES + BRIEF_MACRO}
    labels["TSM"] = "台積電 ADR"
    labels["^TWII"] = "加權指數"
    labels["2330.TW"] = "台股 2330"
    quotes = {}
    for symbol, quote in raw.items():
        if quote:
            close, pct, _diff = quote
            quotes[symbol] = {"label": labels.get(symbol, symbol), "close": close, "pct": pct,
                              "series": series.get(symbol) or []}
    now = taiwan_now()
    try:
        futures = market_pulse._cached("futures", 1800, lambda: _futures_live_or_snapshot(now.date()))
    except Exception:
        futures = None
    try:
        fx = market_pulse._cached("fx", 300, lambda: market_pulse.fetch_usd_twd(requests))
    except Exception:
        fx = None
    if fx and fx.get("series"):
        fx = dict(fx, series=list(fx["series"])[-22:])
    try:
        focus = _build_morning_focus(now)
    except Exception as exc:
        print("⚠️ 早報焦點個股整理失敗：%s" % type(exc).__name__, flush=True)
        focus = None
    try:
        import money_flow
        flows = market_pulse._cached("morning_flows", 900, lambda: money_flow.fetch_flows(requests, now.date()))
    except Exception as exc:
        print("⚠️ 早報資金面讀取失敗：%s" % type(exc).__name__, flush=True)
        flows = None
    return morning_brief.render_sheet({
        "quotes": quotes, "us_date": _QUOTE_DATES.get("^SOX") or _QUOTE_DATES.get("^IXIC"),
        "futures": futures, "fx": fx, "flows": flows, "focus": focus,
        "today": f"{now.month}/{now.day}（週{'一二三四五六日'[now.weekday()]}）",
    })


def _refresh_morning_bubble(wait=False):
    if not _MORNING_REFRESH_LOCK.acquire(blocking=bool(wait)):
        return False
    try:
        if wait:
            with _MORNING_LOCK:
                if _MORNING_CACHE["html"] is not None and time.time() - _MORNING_CACHE["at"] < 30:
                    return True
        html_ = _build_morning_bubble_html()
        if not html_ or not html_.strip():
            return False
        with _MORNING_LOCK:
            _MORNING_CACHE.update(at=time.time(), html=html_)
        return True
    except Exception as exc:
        print("⚠️ 早報整理失敗：%s" % type(exc).__name__, flush=True)
        return False
    finally:
        _MORNING_REFRESH_LOCK.release()

# 2026/12/24 使用者要求先拿掉首頁早報（氣球＋面板）；8 點通知只留指數。要放回來改成 True。
MORNING_BRIEF_ENABLED = False


def _morning_bubble_placeholder():
    import morning_brief
    if not MORNING_BRIEF_ENABLED or not _morning_bubble_visible():
        return ""
    with _MORNING_LOCK:
        html_, at = _MORNING_CACHE["html"], _MORNING_CACHE["at"]
    if html_ is None or time.time() - at > _MORNING_TTL:
        _refresh_in_thread(_refresh_morning_bubble)
    return morning_brief.placeholder(html_)


@app.get("/web/api/morning-brief")
@web_login_required
def web_morning_brief(uid):
    """早報面板內容（全市場公開資料，所有人共用一份）。"""
    with _MORNING_LOCK:
        body, at = _MORNING_CACHE["html"], _MORNING_CACHE["at"]
    if body is None:
        _refresh_morning_bubble(wait=True)
        with _MORNING_LOCK:
            body = _MORNING_CACHE["html"]
        body = body or ""
    elif time.time() - at > _MORNING_TTL:
        _refresh_in_thread(_refresh_morning_bubble)
    response = make_response(body)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _home_chips_placeholder():
    """休市日（週末、國定假日）首頁右下角的「籌碼」泡泡；開盤日不出現，要看就到選股台的「籌碼」。"""
    import home_chips
    today = taiwan_today()
    try:
        closed = not is_twse_trading_day(today)
    except Exception:
        closed = today.weekday() >= 5
    if not closed:
        return ""
    _restore_home_chips()
    with _HOME_CHIPS_LOCK:
        html_, at = _HOME_CHIPS_CACHE["html"], _HOME_CHIPS_CACHE["at"]
    if html_ is None:
        _refresh_in_thread(_refresh_home_chips)
    elif _home_chips_stale(at):
        _refresh_in_thread(_refresh_home_chips_if_stale, delay=20)
    return home_chips.placeholder(today, html_)

_HOME_CHIPS_CACHE = {"at": 0.0, "html": None}

_HOME_CHIPS_LOCK = threading.Lock()

_HOME_CHIPS_REFRESH_LOCK = threading.Lock()


def _home_chips_saved_key():
    """版面程式改過就換一把鑰匙，不會把舊版面的 HTML 拿出來用。"""
    import home_chips
    with open(home_chips.__file__, "rb") as source:
        version = hashlib.sha256(source.read()).hexdigest()[:8]
    return f"home_card:chips:{version}"


def _restore_home_chips():
    """剛重啟記憶體是空的：拿上次存的那份頂著；不是昨晚資料到齊後做的就記 at=0，照樣背景更新。"""
    with _HOME_CHIPS_LOCK:
        if _HOME_CHIPS_CACHE["html"] is not None:
            return
    try:
        saved = _load_shared_data_snapshot(_home_chips_saved_key(), 4 * 86400)
        payload = (saved or {}).get("payload") or {}
        html_, at = payload.get("html"), float(payload.get("at") or 0)
    except Exception as exc:
        print("⚠️ 首頁籌碼專區讀取上次內容失敗：%s" % type(exc).__name__, flush=True)
        return
    with _HOME_CHIPS_LOCK:
        if html_ and _HOME_CHIPS_CACHE["html"] is None:
            _HOME_CHIPS_CACHE.update(at=0.0 if _home_chips_stale(at) else at, html=html_)


def _home_chips_stale(at):
    """十分鐘更新一次；晚上資料（融資約 21:30 公布）到齊後做的，用到隔天開盤前。"""
    return time.time() - at > 600 and not saved_after_last_close(at, (22, 0))


def _refresh_home_chips_if_stale():
    with _HOME_CHIPS_LOCK:
        at = _HOME_CHIPS_CACHE["at"]
    return _home_chips_stale(at) and _refresh_home_chips()


def _refresh_home_chips(wait=False):
    if not _HOME_CHIPS_REFRESH_LOCK.acquire(blocking=bool(wait)):
        return False
    try:
        if wait:
            with _HOME_CHIPS_LOCK:
                if _HOME_CHIPS_CACHE["html"] is not None and time.time() - _HOME_CHIPS_CACHE["at"] < 30:
                    return True
        html_ = _build_home_chips_html()
        if not html_ or not html_.strip():
            return False
        with _HOME_CHIPS_LOCK:
            before, now = _HOME_CHIPS_CACHE["at"], time.time()
            # 內容沒變也要在資料到齊後補記一次時間，重啟後才知道不用重算。
            changed = (_HOME_CHIPS_CACHE["html"] != html_
                       or (saved_after_last_close(now, (22, 0)) and not saved_after_last_close(before, (22, 0))))
            _HOME_CHIPS_CACHE.update(at=now, html=html_)
        if changed:
            try:
                _save_shared_data_snapshot(_home_chips_saved_key(), {"html": html_, "at": now}, data_date=taiwan_today())
            except Exception as exc:
                print("⚠️ 首頁籌碼專區存檔失敗：%s" % type(exc).__name__, flush=True)
        return True
    except Exception as exc:
        print("⚠️ 首頁籌碼專區整理失敗：%s" % type(exc).__name__, flush=True)
        return False
    finally:
        _HOME_CHIPS_REFRESH_LOCK.release()


def _build_home_chips_html():
    import home_chips
    shares = _issued_shares()
    close_rows = _latest_close_rows()
    prices = {code: (row or {}).get("close") for code, row in close_rows.items() if (row or {}).get("close")}
    lock_day, lock = home_chips.lock_board(_inst_rows(with_dealer=True), shares, prices=prices)
    weeks = _chip_store().tdcc_latest(2)
    names = {code: (row or {}).get("name") for code, row in close_rows.items()}
    try:
        from industry_map import base_catalogue
        for code, row in base_catalogue().stocks.items():
            names.setdefault(code, row[0])
    except Exception:
        pass
    big = home_chips.big_board(weeks[0][1], weeks[1][1], names) if len(weeks) >= 2 else []
    mdays = _chip_store().day_snapshots("margin", 5)
    m_day, m_items = home_chips.margin_board(mdays, names)
    return home_chips.render_zones(lock_day, lock, weeks[0][0] if weeks else None, big,
                                   len(weeks) >= 2, margin=(m_day, m_items, len(mdays)))


@app.get("/web/api/home-chips")
@web_login_required
def web_home_chips(uid):
    """法人鎖碼、大戶增加、融資減少（全市場、公開資料，所有人共用一份）；選股台籌碼和休市日泡泡用。"""
    _restore_home_chips()
    with _HOME_CHIPS_LOCK:
        body, at = _HOME_CHIPS_CACHE["html"], _HOME_CHIPS_CACHE["at"]
    if body is None:
        _refresh_home_chips(wait=True)
        with _HOME_CHIPS_LOCK:
            body = _HOME_CHIPS_CACHE["html"]
        if body is None:
            return make_response("", 200)
    elif _home_chips_stale(at):
        _refresh_in_thread(_refresh_home_chips_if_stale, delay=20)
    response = make_response(body)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "private, no-store"
    return response
