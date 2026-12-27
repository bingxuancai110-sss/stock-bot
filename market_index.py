"""大盤：加權指數、官方收盤、台指期夜盤、三大法人合計。"""
import html
import re
import requests
import threading
import time
from datetime import date, datetime, timedelta, timezone
from shared_snapshots import (
    _delete_shared_data_snapshot, _load_shared_data_snapshot, _save_shared_data_snapshot,
)
from stock_quotes import _realtime_cache_lock, _skips_trading_day
from tw_calendar import (
    _is_taiwan_intraday_window, _taiwan_post_close, is_twse_trading_day, taiwan_now, taiwan_today,
)


# --- 大盤指數（Yahoo 日K，固定回傳最新一個交易日收盤資訊） ---
# 今日首頁與盤前摘要都會用到大盤；短時間內重整不需要重複打外部 API。
_taiex_cache = {"at": 0, "data": None}

TAIEX_CACHE_SECONDS = 60

_TAIEX_OFFICIAL_CLOSE_LOCK = threading.Lock()

_TAIEX_OFFICIAL_CLOSE_CACHE = {
    "day": None, "data": None, "attempt_at": 0, "running": False,
    "snapshot_checked_day": None,
}

TAIEX_OFFICIAL_CLOSE_RETRY_SECONDS = 300

# 13:30-15:30 is when official closes are published (TWSE ~13:55, TPEx ~14:03).
# Retry quickly in that window so the daily snapshot is not delayed by a stale 5-minute cooldown.
CLOSE_PUBLISH_RETRY_SECONDS = 30

# 連線逾時／中斷不是「還沒公布」，馬上再試多半就成功；依序等 3、6、12 秒，之後才照上面的間隔。
CLOSE_RECONNECT_SECONDS = (3, 6, 12)


def _close_retry_seconds(default_seconds, now=None):
    current = now if now is not None else taiwan_now()
    if _taiwan_post_close(current) and (current.hour, current.minute) < (15, 30):
        return min(float(default_seconds), float(CLOSE_PUBLISH_RETRY_SECONDS))
    return float(default_seconds)

TAIEX_OFFICIAL_CLOSE_SNAPSHOT_KEY = "taiex_official_close"

TAIEX_OFFICIAL_CLOSE_ATTEMPT_KEY = "taiex_official_close_attempt"

# 首頁盤中大盤不能拿日K或昨日快照假裝即時；獨立以 TWSE MIS 的 t00 指數短快取。
_taiex_intraday_cache = {"day": None, "at": 0, "attempt_at": 0, "data": None}

TAIEX_INTRADAY_CACHE_SECONDS = 15

TAIEX_INTRADAY_MAX_AGE_SECONDS = 180

_TAIEX_INTRADAY_REFRESH_LOCK = threading.Lock()

_TAIEX_INTRADAY_REFRESH_RUNNING = False

_TAIEX_INTRADAY_RETRY_GAP_SECONDS = 10


def _taiex_live_number(value):
    try:
        raw = str(value or "").replace(",", "").strip()
        return None if raw in ("", "-", "--") else float(raw)
    except (TypeError, ValueError):
        return None

_OFFICIAL_DAILY_CLOSE_CACHE = {
    "twse": {"day": None, "quotes": {}, "taiex": None, "retry_after": 0.0,
             "attempt_snapshot_checked_day": None, "attempt_marker_checked_day": None},
    "tpex": {"day": None, "quotes": {}, "retry_after": 0.0,
             "attempt_snapshot_checked_day": None, "attempt_marker_checked_day": None},
}

_OFFICIAL_DAILY_CLOSE_LOCK = threading.RLock()

OFFICIAL_DAILY_CLOSE_RETRY_SECONDS = 300


def _parse_official_close_trade_date(value):
    compact = re.sub(r"\D", "", str(value or ""))
    if len(compact) in (7, 8):
        year_len = len(compact) - 4
        year = int(compact[:year_len])
        year = year + 1911 if year < 1911 else year
        try:
            return date(year, int(compact[year_len:year_len + 2]), int(compact[-2:]))
        except ValueError:
            return None
    parts = [int(part) for part in re.findall(r"\d+", str(value or ""))]
    if len(parts) != 3:
        return None
    year = parts[0] + 1911 if parts[0] < 1911 else parts[0]
    try:
        return date(year, parts[1], parts[2])
    except ValueError:
        return None

_industry_close_store = None


def set_industry_close_store(store):
    """產業地圖的存檔物件建好後交進來，收盤資料才會順手存一份。"""
    global _industry_close_store
    _industry_close_store = store


def _archive_industry_close(market, day, rows, benchmark):
    try:
        store = _industry_close_store
        if store:
            eligible = store.roster if store.roster_day and store.roster_day <= day else {}
            return store.archive(market, day, rows, benchmark, eligible)
    except Exception as exc:
        print("產業地圖保存暫緩：" + type(exc).__name__, flush=True)
    return False


def _fetch_official_daily_close_market(market, now=None, requested_codes=None):
    """Load same-day official closing quotes from TWSE/TPEx only after market close."""
    current = now or taiwan_now()
    if not _taiwan_post_close(current) or market not in ("twse", "tpex"):
        return {}
    day = current.date().strftime("%Y%m%d")
    wanted = set(str(code).strip() for code in (requested_codes or []) if str(code).strip())
    snapshot_key = "official_daily_close_quotes:" + market
    with _OFFICIAL_DAILY_CLOSE_LOCK:
        state = _OFFICIAL_DAILY_CLOSE_CACHE[market]
        if state.get("day") != day:
            state.update(day=day, quotes={}, taiex=None, retry_after=0.0, connect_failures=0, market_complete=False,
                         attempt_snapshot_checked_day=None, attempt_marker_checked_day=None)
        if wanted and wanted.issubset(state.get("quotes") or {}):
            return {code: dict(state["quotes"][code]) for code in wanted}
        if (not wanted and market == "twse" and state.get("taiex")
                and requested_codes is not None):
            return {}
        if state.get("attempt_snapshot_checked_day") != day:
            try:
                saved = _load_shared_data_snapshot(snapshot_key, max_age_seconds=2 * 86400)
                saved_payload = (saved or {}).get("payload") or {}
                if (str((saved or {}).get("data_date") or "")[:10] == current.date().isoformat() and
                        str(saved_payload.get("day") or "") == day):
                    state["quotes"].update({str(code): dict(value) for code, value in
                                            (saved_payload.get("quotes") or {}).items()
                                            if isinstance(value, dict)})
                    state["market_complete"] = saved_payload.get("market_complete") is True
                    if isinstance(saved_payload.get("taiex"), dict):
                        state["taiex"] = dict(saved_payload["taiex"])
                    if (wanted and wanted.issubset(state["quotes"])) or (not wanted and
                            (market == "tpex" or state.get("taiex"))) and requested_codes is not None:
                        state["attempt_snapshot_checked_day"] = day
                        return {code: dict(state["quotes"][code]) for code in wanted} if wanted else {}
            except Exception as exc:
                print("⚠️ 讀取官方盤後行情快照失敗 %s：%s" % (market, type(exc).__name__), flush=True)
            state["attempt_snapshot_checked_day"] = day
        if requested_codes is None and state.get("market_complete"):
            benchmark = (state.get("taiex") or {}).get("pct")
            if _archive_industry_close(market, current.date().isoformat(), state["quotes"], benchmark):
                return {}
        now_epoch = time.time()
        if now_epoch < float(state.get("retry_after") or 0):
            return {}
        attempt_key = "official_daily_close_attempt:" + market
        if state.get("attempt_marker_checked_day") != day:
            try:
                marker = _load_shared_data_snapshot(attempt_key, max_age_seconds=86400)
                marker_payload = (marker or {}).get("payload") or {}
                if (str((marker or {}).get("data_date") or "")[:10] == current.date().isoformat() and
                        str(marker_payload.get("day") or "") == day):
                    retry_after = float(marker_payload.get("retry_after_epoch") or 0)
                    if retry_after > now_epoch:
                        state["retry_after"] = retry_after
                        state["attempt_marker_checked_day"] = day
                        return {}
            except Exception as exc:
                print("⚠️ 讀取官方盤後行情重試狀態失敗 %s：%s" % (market, type(exc).__name__), flush=True)
            state["attempt_marker_checked_day"] = day
        try:
            headers = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"}
            quotes = {}
            market_rows = {}
            taiex = None
            if market == "twse":
                response = requests.get(
                    "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX",
                    params={"date": day, "type": "ALLBUT0999", "response": "json"},
                    headers=headers, timeout=6)
                response.raise_for_status()
                payload = response.json()
                if str(payload.get("date") or "").replace("-", "")[:8] != day:
                    raise ValueError("TWSE MI_INDEX 日期不是今日")
                tables = payload.get("tables") or []
                for table in tables:
                    fields = [str(item).strip() for item in (table.get("fields") or [])]
                    rows = table.get("data") or []
                    if "指數" in fields and "收盤指數" in fields and "漲跌百分比(%)" in fields:
                        idx = fields.index("指數")
                        row = next((item for item in rows if len(item) > idx and
                                    str(item[idx]).strip() == "發行量加權股價指數"), None)
                        if row:
                            get = lambda name: row[fields.index(name)] if name in fields and fields.index(name) < len(row) else ""
                            close = _taiex_live_number(get("收盤指數"))
                            change = _taiex_live_number(get("漲跌點數"))
                            pct = _taiex_live_number(get("漲跌百分比(%)"))
                            sign_text = re.sub(r"<[^>]*>", "", str(get("漲跌(+/-)"))).strip()
                            signed_change = (-abs(change) if sign_text == "-" else abs(change)) if change is not None else None
                            if close and signed_change is not None and pct is not None:
                                previous = close - signed_change
                                taiex = {"close": f"{close:,.2f}",
                                         "sign": "+" if signed_change > 0 else ("-" if signed_change < 0 else ""),
                                         "pts": f"{abs(signed_change):,.2f}", "pct": f"{pct:+.2f}",
                                         "date": day, "previous_close": f"{previous:,.2f}",
                                         "updated_at": f"{current.date().isoformat()} 13:30",
                                         "source": "TWSE MI_INDEX 官方正式收盤", "close_is_final": True}
                    if not all(name in fields for name in ("證券代號", "收盤價", "漲跌價差", "漲跌(+/-)")):
                        continue
                    ci, pi, di, si = (fields.index(name) for name in ("證券代號", "收盤價", "漲跌價差", "漲跌(+/-)"))
                    for row in rows:
                        if len(row) <= max(ci, pi, di, si):
                            continue
                        code = str(row[ci] or "").strip()
                        close = _taiex_live_number(row[pi])
                        change = _taiex_live_number(row[di])
                        sign_text = re.sub(r"<[^>]*>", "", str(row[si] or "")).strip()
                        if not code or not close or close <= 0 or change is None:
                            continue
                        change = -abs(change) if sign_text == "-" else abs(change)
                        previous = close - change
                        if previous <= 0:
                            continue
                        market_rows[code] = {"close": close, "previous_close": previous,
                                        "pct": change / previous * 100,
                                        "close_date": day, "close_time": "13:30",
                                        "updated_at": f"{current.date().isoformat()} 13:30",
                                        "quote_updated_at": current.isoformat(), "fetched_at": current.isoformat(),
                                        "trade_at": f"{current.date().isoformat()} 13:30:00",
                                        "has_live_trade_price": True, "close_is_final": True,
                                        "volume": _taiex_live_number(row[fields.index("成交股數")]) if "成交股數" in fields and len(row) > fields.index("成交股數") else None,
                                        "turnover": _taiex_live_number(row[fields.index("成交金額")]) if "成交金額" in fields and len(row) > fields.index("成交金額") else None,
                                        "source": "TWSE MI_INDEX 官方正式收盤"}
                if not market_rows and (wanted or not taiex):
                    raise ValueError("TWSE MI_INDEX 未提供可用個股收盤價")
            else:
                response = requests.get(
                    "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc",
                    params={"date": current.strftime("%Y/%m/%d"), "id": "",
                            "response": "json", "type": "EW", "order": "0", "sort": "asc"},
                    headers=headers, timeout=8)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or _parse_official_close_trade_date(payload.get("date")) != current.date():
                    raise ValueError("TPEx 日收盤回應日期或格式錯誤")
                for table in payload.get("tables") or []:
                    fields = [str(item).strip() for item in (table.get("fields") or [])]
                    if not all(name in fields for name in ("代號", "收盤", "漲跌")):
                        continue
                    ci, pi, di = (fields.index(name) for name in ("代號", "收盤", "漲跌"))
                    for row in table.get("data") or []:
                        if len(row) <= max(ci, pi, di):
                            continue
                        code = str(row[ci] or "").strip()
                        close = _taiex_live_number(row[pi])
                        change = _taiex_live_number(row[di])
                        if not code or not close or close <= 0 or change is None:
                            continue
                        previous = close - change
                        if previous <= 0:
                            continue
                        market_rows[code] = {"close": close, "previous_close": previous,
                                        "pct": change / previous * 100,
                                        "close_date": day, "close_time": "13:30",
                                        "updated_at": f"{current.date().isoformat()} 13:30",
                                        "quote_updated_at": current.isoformat(), "fetched_at": current.isoformat(),
                                        "trade_at": f"{current.date().isoformat()} 13:30:00",
                                        "has_live_trade_price": True, "close_is_final": True,
                                        "volume": _taiex_live_number(row[fields.index("成交股數")]) if "成交股數" in fields and len(row) > fields.index("成交股數") else None,
                                        "turnover": _taiex_live_number(row[fields.index("成交金額(元)")]) if "成交金額(元)" in fields and len(row) > fields.index("成交金額(元)") else None,
                                        "issued_shares": _taiex_live_number(row[fields.index("發行股數")]) if "發行股數" in fields and len(row) > fields.index("發行股數") else None,
                                        "source": "TPEx 官方日收盤"}
                if wanted and not market_rows:
                    raise ValueError("TPEx 官方收盤資料尚無今日行情")
            quotes = {code: item for code, item in market_rows.items()
                      if requested_codes is None or code in wanted}
            if not market_rows and (market == "tpex" or not taiex):
                raise ValueError("交易所未提供可用收盤資料")
            state["quotes"].update(quotes)
            if requested_codes is None and market_rows:
                state["market_complete"] = True
            if taiex:
                state["taiex"] = taiex
            state["retry_after"] = 0.0
            state["connect_failures"] = 0
            if market == "twse":
                _OFFICIAL_DAILY_CLOSE_CACHE["twse"]["taiex"] = taiex or state.get("taiex")
            try:
                _save_shared_data_snapshot(
                    snapshot_key, {"day": day, "quotes": state["quotes"], "taiex": state.get("taiex"),
                                   "market_complete": bool(state.get("market_complete"))},
                    data_date=current.date(), source_meta={"source": market.upper() + " official daily close", "day": day})
                _delete_shared_data_snapshot(attempt_key)
            except Exception as exc:
                print("⚠️ 保存官方盤後行情快照失敗 %s：%s" % (market, type(exc).__name__), flush=True)
            _archive_industry_close(market, current.date().isoformat(), market_rows, (taiex or {}).get("pct"))
            return {code: dict(state["quotes"][code]) for code in wanted if code in state["quotes"]} if wanted else {}
        except Exception as exc:
            wait = _close_retry_seconds(OFFICIAL_DAILY_CLOSE_RETRY_SECONDS)
            failures = 0
            if isinstance(exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
                failures = int(state.get("connect_failures") or 0) + 1
                if failures <= len(CLOSE_RECONNECT_SECONDS):
                    wait = min(wait, CLOSE_RECONNECT_SECONDS[failures - 1])
            state["connect_failures"] = failures
            retry_after = time.time() + wait
            state["retry_after"] = retry_after
            try:
                _save_shared_data_snapshot(attempt_key, {"day": day, "retry_after_epoch": retry_after},
                    data_date=current.date(), source_meta={"source": market.upper() + " close retry cooldown", "day": day})
            except Exception:
                pass
            print("⚠️ 讀取官方盤後行情失敗 %s：%s，%.0f 秒後可再試" % (market, type(exc).__name__, wait), flush=True)
            return {}


def _official_close_reconnect_wait():
    """因連線失敗而該馬上再試時，回傳還要等幾秒；沒有這種情況回傳 None。"""
    with _OFFICIAL_DAILY_CLOSE_LOCK:
        waits = [float(state.get("retry_after") or 0) - time.time()
                 for state in _OFFICIAL_DAILY_CLOSE_CACHE.values()
                 if 0 < int(state.get("connect_failures") or 0) <= len(CLOSE_RECONNECT_SECONDS)]
    return max(0.0, max(waits)) if waits else None


def _fetch_official_daily_close_quotes(codes, market_suffix=None, now=None):
    """Use official daily data as a close-only fallback and return requested symbols."""
    symbols = list(dict.fromkeys(str(code).strip() for code in (codes or []) if str(code).strip()))
    if not symbols:
        return {}
    suffixes = market_suffix if isinstance(market_suffix, dict) else {}
    need_twse = any(suffixes.get(code) != ".TWO" for code in symbols)
    need_tpex = any(suffixes.get(code) != ".TW" for code in symbols)
    twse_codes = [code for code in symbols if suffixes.get(code) != ".TWO"] if need_twse else []
    tpex_codes = [code for code in symbols if suffixes.get(code) != ".TW"] if need_tpex else []
    twse = _fetch_official_daily_close_market("twse", now=now, requested_codes=twse_codes) if need_twse else {}
    tpex = _fetch_official_daily_close_market("tpex", now=now, requested_codes=tpex_codes) if need_tpex else {}
    result = {}
    for code in symbols:
        preferred = twse if suffixes.get(code) == ".TW" else tpex if suffixes.get(code) == ".TWO" else {}
        other = tpex if preferred is twse else twse
        quote = preferred.get(code) if preferred else None
        quote = quote or other.get(code)
        if quote:
            result[code] = dict(quote)
    return result


def _fetch_twse_mi_index_close_uncached(now=None):
    """Get today's published TAIEX close from the official TWSE daily report."""
    current = now or taiwan_now()
    _fetch_official_daily_close_market("twse", now=current, requested_codes=[])
    with _OFFICIAL_DAILY_CLOSE_LOCK:
        state = _OFFICIAL_DAILY_CLOSE_CACHE.get("twse") or {}
        return dict(state["taiex"]) if state.get("day") == current.date().strftime("%Y%m%d") and state.get("taiex") else None


def _schedule_taiex_intraday_refresh():
    """Refresh official index in the background; at most one request runs at a time."""
    global _TAIEX_INTRADAY_REFRESH_RUNNING
    now_epoch = time.time()
    with _TAIEX_INTRADAY_REFRESH_LOCK:
        if _TAIEX_INTRADAY_REFRESH_RUNNING:
            return False
        _TAIEX_INTRADAY_REFRESH_RUNNING = True
    with _realtime_cache_lock:
        _taiex_intraday_cache["attempt_at"] = now_epoch

    def worker():
        global _TAIEX_INTRADAY_REFRESH_RUNNING
        try:
            data = fetch_taiex_intraday(force_refresh=True, stale_while_revalidate=False)
            if data:
                print("⚡ TAIEX 即時指數背景更新完成：%s" % data.get("updated_at", "時間未知"), flush=True)
        except Exception as exc:
            print("⚠️ TAIEX 背景更新失敗：%s" % type(exc).__name__, flush=True)
        finally:
            with _TAIEX_INTRADAY_REFRESH_LOCK:
                _TAIEX_INTRADAY_REFRESH_RUNNING = False

    try:
        threading.Thread(target=worker, name="taiex-intraday-refresh", daemon=True).start()
        return True
    except Exception:
        with _TAIEX_INTRADAY_REFRESH_LOCK:
            _TAIEX_INTRADAY_REFRESH_RUNNING = False
        return False


def fetch_taiex_intraday(force_refresh=False, now=None, stale_while_revalidate=False):
    """取得 TWSE MIS 官方盤中加權指數；只接受今日且三分鐘內的實際報價。

    頁面渲染可開啟 stale_while_revalidate：有今日最後有效資料就立即回傳並排程刷新；
    從未拿到今日資料時立即回傳 None，讓前端在互動後的 API 再更新，而不是卡住頁面。
    一般/推播呼叫預設仍同步取得，且不使用日K或昨收冒充即時指數。
    """
    current = now or taiwan_now()
    if not _is_taiwan_intraday_window(current):
        return None
    today = current.date().isoformat()
    epoch_now = time.time()
    stale_result = None
    schedule_refresh = False
    with _realtime_cache_lock:
        # Cross-day safety: yesterday's last valid index must never be shown as today's live data.
        if _taiex_intraday_cache.get("day") != today:
            _taiex_intraday_cache.update({"day": today, "at": 0, "attempt_at": 0, "data": None})
        cached = _taiex_intraday_cache.get("data")
        cache_at = float(_taiex_intraday_cache.get("at") or 0)
        attempt_at = float(_taiex_intraday_cache.get("attempt_at") or 0)
        cached_today = isinstance(cached, dict) and bool(cache_at)
        if (not force_refresh and cached_today and
                epoch_now - cache_at < TAIEX_INTRADAY_CACHE_SECONDS):
            result = dict(cached)
            result.pop("stale", None)
            result.pop("cache_age_seconds", None)
            return result
        if stale_while_revalidate and not force_refresh:
            if cached_today:
                stale_result = dict(cached)
                age = max(0, int(epoch_now - cache_at))
                stale_result["stale"] = age >= TAIEX_INTRADAY_CACHE_SECONDS
                stale_result["cache_age_seconds"] = age
            # Keep retries bounded if TWSE MIS is down. A failed upstream shouldn't cause every
            # 15-second page poll to launch another network call.
            schedule_refresh = (not attempt_at or epoch_now - attempt_at >= _TAIEX_INTRADAY_RETRY_GAP_SECONDS)
        else:
            _taiex_intraday_cache["attempt_at"] = epoch_now
    if stale_while_revalidate and not force_refresh:
        if schedule_refresh:
            _schedule_taiex_intraday_refresh()
        return stale_result

    try:
        response = requests.get(
            "https://mis.twse.com.tw/stock/api/getStockInfo.jsp",
            params={"ex_ch": "tse_t00.tw", "json": "1", "delay": "0",
                    "_": int(epoch_now * 1000)},
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"},
            timeout=6)
        response.raise_for_status()
        rows = response.json().get("msgArray") or []
        row = next((item for item in rows if isinstance(item, dict) and
                    str(item.get("c") or "").lower() == "t00"), None)
        if not row:
            raise ValueError("TWSE MIS 未回傳 t00 加權指數")
        expected = current.strftime("%Y%m%d")
        if str(row.get("d") or "") != expected:
            raise ValueError(f"TWSE MIS 資料日 {row.get('d')} 非今日 {expected}")
        close, previous = _taiex_live_number(row.get("z")), _taiex_live_number(row.get("y"))
        if close is None or close <= 0 or previous is None or previous <= 0:
            raise ValueError("TWSE MIS 即時指數或昨收缺失")
        quote_epoch = _taiex_live_number(row.get("tlong"))
        if quote_epoch is not None:
            quote_epoch /= 1000.0
            if abs(epoch_now - quote_epoch) > TAIEX_INTRADAY_MAX_AGE_SECONDS:
                raise ValueError("TWSE MIS 即時指數時間過舊")
        quote_time = str(row.get("t") or row.get("%") or "").strip()
        if not quote_time:
            raise ValueError("TWSE MIS 未回傳即時時間")
        diff = close - previous
        data = {
            "close": close, "previous_close": previous, "diff": diff,
            "pct": diff / previous * 100, "date": expected,
            "updated_at": f"{expected[:4]}-{expected[4:6]}-{expected[6:]} {quote_time}",
            "source": "TWSE MIS 即時加權指數", "is_intraday": True,
        }
        with _realtime_cache_lock:
            _taiex_intraday_cache.update({"day": today, "at": epoch_now,
                                          "attempt_at": epoch_now, "data": data})
        return data
    except Exception as exc:
        print(f"⚠️ 抓取 TWSE MIS 即時 TAIEX 失敗：{exc}")
        # 盤中偶發性網路／TWSE MIS timeout 時，不要把剛剛成功取得的
        # 「今天」大盤直接清成 None，否則首頁會突然從有數字變成「資料尚未更新」。
        # 保留同一交易日最後一筆有效值，並標記 stale，讓 UI 可以明確顯示
        # 「最近有效」而不是把舊日資料冒充今天。
        with _realtime_cache_lock:
            cached_day = _taiex_intraday_cache.get("day")
            cached_data = _taiex_intraday_cache.get("data")
            # Don't move the successful-fetch timestamp forward on a failed request: that would
            # falsely make an old quote appear fresh and suppress timely retries.
            _taiex_intraday_cache["attempt_at"] = epoch_now
            if cached_day == today and isinstance(cached_data, dict):
                sticky = dict(cached_data)
                sticky["stale"] = True
                sticky["stale_reason"] = str(exc)
                sticky["cache_age_seconds"] = max(0, int(epoch_now - float(_taiex_intraday_cache.get("at") or 0)))
                _taiex_intraday_cache["data"] = sticky
                return sticky
            _taiex_intraday_cache.update({"day": today, "data": None})
        return None


def _fetch_taiex_historical_close_uncached(now=None):
    """用證交所月歷史資料補取同日正式收盤，避免 MIS 暫斷就整頁無大盤。"""
    current = now or taiwan_now()
    if not _taiwan_post_close(current):
        return None
    try:
        daily_index = _fetch_twse_mi_index_close_uncached(current)
        if daily_index:
            return daily_index
    except Exception as exc:
        print("⚠️ TWSE 每日收盤報表取加權指數失敗：%s" % type(exc).__name__, flush=True)
    expected = current.date()

    def month_rows(month_start):
        response = requests.get(
            "https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST",
            params={"date": month_start.strftime("%Y%m01"), "response": "json"},
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"},
            timeout=8)
        response.raise_for_status()
        payload = response.json()
        fields = payload.get("fields") or []
        rows = payload.get("data") or []
        date_index = next((i for i, name in enumerate(fields) if str(name).strip() in ("日期", "Date")), None)
        close_index = next((i for i, name in enumerate(fields) if str(name).strip() in ("收盤指數", "ClosingIndex")), None)
        if date_index is None or close_index is None:
            raise ValueError("TWSE 指數歷史欄位不完整")
        parsed = []
        for row in rows:
            if not isinstance(row, (list, tuple)) or max(date_index, close_index) >= len(row):
                continue
            raw_date = str(row[date_index] or "").strip()
            try:
                parts = [int(part) for part in re.findall(r"\d+", raw_date)]
                if len(parts) != 3:
                    continue
                year = parts[0] + 1911 if parts[0] < 1911 else parts[0]
                trade_date = date(year, parts[1], parts[2])
            except (TypeError, ValueError):
                continue
            close = _taiex_live_number(row[close_index])
            if close and close > 0:
                parsed.append((trade_date, close))
        return parsed

    first_of_month = expected.replace(day=1)
    rows = month_rows(first_of_month)
    current_rows = sorted((d, value) for d, value in rows if d <= expected)
    target = next((value for d, value in current_rows if d == expected), None)
    previous = next((value for d, value in reversed(current_rows) if d < expected), None)
    if target is None:
        raise ValueError("TWSE 歷史指數尚無同日正式收盤")
    if previous is None:
        previous_month = (first_of_month - timedelta(days=1)).replace(day=1)
        prior_rows = sorted((d, value) for d, value in month_rows(previous_month) if d < expected)
        previous = prior_rows[-1][1] if prior_rows else None
    if previous is None:
        raise ValueError("TWSE 歷史指數缺少前一交易日收盤")
    diff = target - previous
    expected_key = expected.strftime("%Y%m%d")
    return {
        "close": f"{target:,.2f}",
        "sign": "+" if diff > 0 else ("-" if diff < 0 else ""),
        "pts": f"{abs(diff):,.2f}",
        "pct": f"{diff / previous * 100:+.2f}",
        "date": expected_key,
        "previous_close": f"{previous:,.2f}",
        "updated_at": f"{expected.isoformat()} 13:30",
        "source": "TWSE MI_5MINS_HIST 官方正式收盤",
        "close_is_final": True,
    }


def _fetch_taiex_official_close_uncached(now=None):
    """取得 TWSE MIS 同日加權指數正式收盤；資料不完整時回傳 None，不降級冒充收盤。

    Yahoo 日K在集合競價後可能仍停在盤中最後一筆（例如 2026/08/27 回 45,969），
    不能與前一日正式收盤相除後標為當日收盤漲跌。收盤後優先以 TWSE MIS 的
    t00 z/y 與收盤時間為唯一首頁收盤口徑。
    """
    current = now or taiwan_now()
    if not _taiwan_post_close(current):
        return None
    expected = current.strftime("%Y%m%d")
    try:
        response = requests.get(
            "https://mis.twse.com.tw/stock/api/getStockInfo.jsp",
            params={"ex_ch": "tse_t00.tw", "json": "1", "delay": "0",
                    "_": int(time.time() * 1000)},
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"},
            timeout=(3, 5))
        response.raise_for_status()
        rows = response.json().get("msgArray") or []
        row = next((item for item in rows if isinstance(item, dict) and
                    str(item.get("c") or "").lower() == "t00"), None)
        if not row or str(row.get("d") or "") != expected:
            raise ValueError("TWSE MIS 未回傳同日 t00 收盤資料")
        close = _taiex_live_number(row.get("z"))
        previous = _taiex_live_number(row.get("y"))
        close_time = str(row.get("t") or "").strip()
        try:
            hour, minute = (int(part) for part in close_time.split(":")[:2])
        except (TypeError, ValueError):
            hour = minute = -1
        if (close is None or close <= 0 or previous is None or previous <= 0 or
                (hour, minute) < (13, 30)):
            raise ValueError("TWSE MIS 正式收盤價格、昨收或收盤時間缺失")
        diff = close - previous
        return {
            "close": f"{close:,.2f}",
            "sign": "+" if diff > 0 else ("-" if diff < 0 else ""),
            "pts": f"{abs(diff):,.2f}",
            "pct": f"{diff / previous * 100:+.2f}",
            "date": expected,
            "previous_close": f"{previous:,.2f}",
            "updated_at": f"{expected[:4]}-{expected[4:6]}-{expected[6:]} {close_time}",
            "source": "TWSE MIS 加權指數正式收盤",
            "close_is_final": True,
        }
    except Exception as exc:
        print(f"⚠️ TWSE MIS 正式收盤失敗，改查官方歷史收盤：{type(exc).__name__}", flush=True)
        try:
            return _fetch_taiex_historical_close_uncached(current)
        except Exception as history_exc:
            print(f"⚠️ TWSE 官方歷史 TAIEX 收盤也失敗：{type(history_exc).__name__}", flush=True)
            return None


def fetch_taiex_official_close(now=None):
    """Reuse the persisted official close for today before contacting TWSE MIS."""
    current = now or taiwan_now()
    if not _taiwan_post_close(current):
        return None
    day = current.date().isoformat()
    now_epoch = time.time()
    with _TAIEX_OFFICIAL_CLOSE_LOCK:
        state = _TAIEX_OFFICIAL_CLOSE_CACHE
        if state.get("day") != day:
            state.update(day=day, data=None, attempt_at=0, running=False,
                         snapshot_checked_day=None, retry_after_epoch=0,
                         attempt_snapshot_checked_day=None)
        cached = dict(state["data"]) if isinstance(state.get("data"), dict) else None
        if cached:
            return cached
        if (state.get("running") or now_epoch < float(state.get("retry_after_epoch") or 0) or
                now_epoch - float(state.get("attempt_at") or 0) < _close_retry_seconds(TAIEX_OFFICIAL_CLOSE_RETRY_SECONDS, current)):
            return cached
        check_snapshot = state.get("snapshot_checked_day") != day
        state.update(running=True, attempt_at=now_epoch)
    try:
        value = None
        if check_snapshot:
            try:
                saved = _load_shared_data_snapshot(
                    TAIEX_OFFICIAL_CLOSE_SNAPSHOT_KEY, max_age_seconds=7 * 86400)
                saved_payload = (saved or {}).get("payload") or {}
                if (str((saved or {}).get("data_date") or "")[:10] == day and
                        str(saved_payload.get("date") or "").replace("-", "")[:8] == day.replace("-", "") and
                        saved_payload.get("close_is_final") and
                        "正式收盤" in str(saved_payload.get("source") or "")):
                    value = dict(saved_payload)
                    value["persisted"] = True
                    print("⚡ 還原今日加權指數正式收盤快照 %s" % day, flush=True)
            except Exception as exc:
                print("⚠️ 讀取加權指數收盤快照失敗：%s" % type(exc).__name__, flush=True)
            finally:
                with _TAIEX_OFFICIAL_CLOSE_LOCK:
                    if _TAIEX_OFFICIAL_CLOSE_CACHE.get("day") == day:
                        _TAIEX_OFFICIAL_CLOSE_CACHE["snapshot_checked_day"] = day
        # Failed fetch cooldown survives a Render restart, so repeated page visits
        # cannot stampede TWSE while MIS and the historical endpoint are unavailable.
        check_attempt_snapshot = False
        with _TAIEX_OFFICIAL_CLOSE_LOCK:
            check_attempt_snapshot = (
                _TAIEX_OFFICIAL_CLOSE_CACHE.get("day") == day and
                _TAIEX_OFFICIAL_CLOSE_CACHE.get("attempt_snapshot_checked_day") != day)
        if value is None and check_attempt_snapshot:
            try:
                attempted = _load_shared_data_snapshot(
                    TAIEX_OFFICIAL_CLOSE_ATTEMPT_KEY, max_age_seconds=86400)
                attempted_payload = (attempted or {}).get("payload") or {}
                if (str((attempted or {}).get("data_date") or "")[:10] == day and
                        str(attempted_payload.get("day") or "") == day):
                    retry_after = float(attempted_payload.get("retry_after_epoch") or 0)
                    if retry_after > now_epoch:
                        with _TAIEX_OFFICIAL_CLOSE_LOCK:
                            if _TAIEX_OFFICIAL_CLOSE_CACHE.get("day") == day:
                                _TAIEX_OFFICIAL_CLOSE_CACHE["retry_after_epoch"] = retry_after
                        return None
            except Exception as exc:
                print("⚠️ 讀取加權指數重試狀態失敗：%s" % type(exc).__name__, flush=True)
            finally:
                with _TAIEX_OFFICIAL_CLOSE_LOCK:
                    if _TAIEX_OFFICIAL_CLOSE_CACHE.get("day") == day:
                        _TAIEX_OFFICIAL_CLOSE_CACHE["attempt_snapshot_checked_day"] = day
        if value is None:
            value = _fetch_taiex_official_close_uncached(current)
            if value is None:
                retry_after = time.time() + _close_retry_seconds(TAIEX_OFFICIAL_CLOSE_RETRY_SECONDS, current)
                with _TAIEX_OFFICIAL_CLOSE_LOCK:
                    if _TAIEX_OFFICIAL_CLOSE_CACHE.get("day") == day:
                        _TAIEX_OFFICIAL_CLOSE_CACHE["retry_after_epoch"] = retry_after
                try:
                    _save_shared_data_snapshot(
                        TAIEX_OFFICIAL_CLOSE_ATTEMPT_KEY,
                        {"day": day, "retry_after_epoch": retry_after},
                        data_date=current.date(),
                        source_meta={"source": "TWSE close retry cooldown", "day": day},
                    )
                except Exception as exc:
                    print("⚠️ 保存加權指數重試狀態失敗：%s" % type(exc).__name__, flush=True)
        with _TAIEX_OFFICIAL_CLOSE_LOCK:
            if _TAIEX_OFFICIAL_CLOSE_CACHE.get("day") == day and value:
                _TAIEX_OFFICIAL_CLOSE_CACHE["data"] = dict(value)
        if (value and not value.get("persisted") and value.get("close_is_final") and
                "正式收盤" in str(value.get("source") or "")):
            _save_shared_data_snapshot(
                TAIEX_OFFICIAL_CLOSE_SNAPSHOT_KEY, value,
                data_date=current.date(),
                source_meta={"source": str(value.get("source") or "TWSE official TAIEX close"), "day": day},
            )
            try:
                _delete_shared_data_snapshot(TAIEX_OFFICIAL_CLOSE_ATTEMPT_KEY)
            except Exception:
                pass
        return value
    finally:
        with _TAIEX_OFFICIAL_CLOSE_LOCK:
            if _TAIEX_OFFICIAL_CLOSE_CACHE.get("day") == day:
                _TAIEX_OFFICIAL_CLOSE_CACHE["running"] = False

_taifex_night_cache = {"at": 0, "data": None}

TAIFEX_NIGHT_CACHE_SECONDS = 300

TAIFEX_NIGHT_URL = "https://www.taifex.com.tw/cht/3/futDailyMarketReport"

TAIFEX_NIGHT_MAX_AGE_DAYS = 3


def _latest_taifex_night_data_date(reference_date=None):
    """盤前可用的最新 TX 夜盤歸屬日；週一回推至前週五。"""
    day = reference_date if isinstance(reference_date, date) else taiwan_today()
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _taifex_number(value):
    """把 TAIFEX HTML／JSON 的數字字串轉成 float；箭頭與缺值視為格式，不是數字。"""
    if value in (None, "", "-", "NULL", "null"):
        return None
    try:
        text = str(value).replace(",", "").replace("%", "").replace("−", "-")
        text = re.sub(r"[^0-9+\-.]", "", text).strip()
        if not text or text in ("-", "+", "."):
            return None
        return float(text)
    except (TypeError, ValueError):
        return None


def _taifex_clean_html_text(value):
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _taifex_expiration_date(year, month):
    """TAIFEX 月台指期的第三個星期三，用來排除資料日後仍殘留的到期月。"""
    first = date(year, month, 1)
    days_to_wednesday = (2 - first.weekday()) % 7
    return first + timedelta(days=days_to_wednesday + 14)


def _taifex_month_is_expired(month_text, data_date):
    if not re.fullmatch(r"\d{6}", str(month_text or "")):
        return True
    try:
        year, month = int(month_text[:4]), int(month_text[4:6])
        month_date = date(year, month, 1)
        data_month = date(data_date.year, data_date.month, 1)
        if month_date < data_month:
            return True
        if month_date == data_month and data_date >= _taifex_expiration_date(year, month):
            return True
        return False
    except (TypeError, ValueError):
        return True


def _parse_taifex_night_html(page_text):
    """解析官方 futDailyMarketReport 的 TX 盤後主表，回傳候選列與資料日。"""
    heading = re.search(
        r"(\d{4}/\d{1,2}/\d{1,2})(?:\s|&nbsp;|&#160;)+15:00~次日05:00\s*盤後交易時段行情表",
        page_text or "", flags=re.IGNORECASE)
    if not heading:
        return None
    try:
        data_date = date.fromisoformat(heading.group(1).replace("/", "-"))
    except ValueError:
        return None

    table_match = re.search(
        r"盤後交易時段行情表.*?<table\b[^>]*>(.*?)</table>",
        page_text or "", flags=re.IGNORECASE | re.DOTALL)
    if not table_match:
        return None
    rows = []
    for row_html in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table_match.group(1),
                               flags=re.IGNORECASE | re.DOTALL):
        cells = [
            _taifex_clean_html_text(cell)
            for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row_html,
                                   flags=re.IGNORECASE | re.DOTALL)
        ]
        if len(cells) < 8:
            continue
        contract_month = cells[1].strip()
        # 只接受單一月份；202609/202610 等價差列不能冒充近月。
        if not re.fullmatch(r"\d{6}", contract_month):
            continue
        last = _taifex_number(cells[5])
        if last is None or _taifex_month_is_expired(contract_month, data_date):
            continue
        rows.append({
            "month": contract_month,
            "close": last,
            "diff": _taifex_number(cells[6]),
            "pct": _taifex_number(cells[7]),
        })
    if not rows:
        return None
    return {"data_date": data_date, "rows": rows}


def fetch_taifex_night_summary():
    """取得官方 TX 近月盤後資料；以夜盤歸屬日查詢，過舊或解析失敗不顯示舊值。"""
    now = time.time()
    today = taiwan_today()
    expected_data_date = _latest_taifex_night_data_date(today)
    with _realtime_cache_lock:
        cached = _taifex_night_cache.get("data")
        cached_date = None
        try:
            if isinstance(cached, dict) and cached.get("date"):
                cached_date = date.fromisoformat(str(cached["date"]).replace("/", "-")[:10])
        except (TypeError, ValueError):
            cached_date = None
        # 快取壽命仍未到，但資料日若落後最新可用交易日，必須立即重抓。
        if (cached is not None and cached_date == expected_data_date and
                now - _taifex_night_cache.get("at", 0) < TAIFEX_NIGHT_CACHE_SECONDS):
            return cached
    # 夜盤 15:00 至次日 05:00 的資料，官方要求以次日歸屬日期查詢。
    query_dates = [today + timedelta(days=1)] + [today - timedelta(days=offset) for offset in range(0, 8)]
    headers = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"}
    request_errors = []
    for query_date in query_dates:
        try:
            params = {
                "queryDate": query_date.strftime("%Y/%m/%d"),
                "marketCode": "1",
                "MarketCode": "1",
                "commodity_id": "TX",
                "commodity_id2": "",
            }
            # 官方 futDailyMarketReport 的查詢表單是 POST；使用 GET 可能只回傳
            # 預設頁面，導致日期／夜盤資料沒有跟著 queryDate 更新。
            response = requests.post(TAIFEX_NIGHT_URL, data=params,
                                     headers=headers, timeout=15)
            response.raise_for_status()
            parsed = _parse_taifex_night_html(response.text)
            if not parsed:
                continue
            data_date = parsed["data_date"]
            # 盤前只接受最新可用交易日的夜盤；不能因三日容許快取把 8/24
            # 仍包裝成 8/26 的可用夜盤。週一的最新值仍可合理地是前週五。
            if data_date > today or data_date < expected_data_date:
                continue
            row = min(parsed["rows"], key=lambda item: item["month"])
            result = {
                "close": row["close"],
                "diff": row.get("diff"),
                "pct": row.get("pct"),
                "date": data_date.strftime("%Y/%m/%d"),
                "contract": f"TX {row['month']}",
                "source": "TAIFEX futDailyMarketReport（官方盤後歸屬日）",
            }
            with _realtime_cache_lock:
                _taifex_night_cache["at"] = time.time()
                _taifex_night_cache["data"] = result
            return result
        except Exception as exc:
            request_errors.append(f"{query_date.isoformat()}: {exc}")
            continue
    if request_errors:
        print(f"⚠️ 抓取台指期夜盤官方資料部分日期失敗，已繼續回退：{request_errors[-1]}")
    # 不使用過時 OpenAPI 或舊快照填補，以免再次顯示錯價。
    with _realtime_cache_lock:
        _taifex_night_cache["at"] = time.time()
        _taifex_night_cache["data"] = None
    return None


def _saved_taiex_close_before_open(current):
    """開盤前和休市日：沿用上次存好的官方收盤；不是最近一個交易日的就回 None。"""
    today = current.date()
    if is_twse_trading_day(today) and (current.hour, current.minute) >= (9, 0):
        return None
    try:
        saved = (_load_shared_data_snapshot(TAIEX_OFFICIAL_CLOSE_SNAPSHOT_KEY, max_age_seconds=15 * 86400) or {}).get("payload") or {}
        day = datetime.strptime(str(saved.get("date") or "").replace("-", "")[:8], "%Y%m%d").date()
    except Exception:
        return None
    if not saved.get("close_is_final") or day >= today or _skips_trading_day(day, today):
        return None
    return dict(saved, persisted=True)


def fetch_taiex_summary():
    """
    抓加權指數。收盤後以 TWSE MIS t00 的同日正式收盤優先；其他時段才使用
    Yahoo 的日K序列（^TWII）提供最新可驗證交易日收盤資訊。

    Yahoo 日K有時間戳，適合辨識一般交易日資料日；但集合競價後若其日K尚未
    寫入正式收盤，則不能拿日K的盤中最後一筆與昨日正式收盤混算為今日收盤報酬。
    當日官方 MIS 收盤暫缺時回傳 None，呼叫端必須明示資料尚未確認。
    回傳 dict（含 date），失敗回傳 None。
    """
    current = taiwan_now()
    if _taiwan_post_close(current):
        official_close = fetch_taiex_official_close(current)
        if official_close is not None:
            with _realtime_cache_lock:
                _taiex_cache["at"] = time.time()
                _taiex_cache["data"] = official_close
            return official_close
        # 收盤後不可退回可能尚未反映市撮價的 Yahoo 日K；寧可顯示資料待確認。
        return None
    now = time.time()
    with _realtime_cache_lock:
        if _taiex_cache["data"] is not None and now - _taiex_cache["at"] < TAIEX_CACHE_SECONDS:
            return _taiex_cache["data"]
    # Yahoo 的大盤日K過了午夜常缺最後一兩天，會把前天的漲跌當成最新；有存好的官方收盤就用官方的。
    saved_close = _saved_taiex_close_before_open(current)
    if saved_close:
        with _realtime_cache_lock:
            _taiex_cache.update(at=time.time(), data=saved_close)
        return saved_close
    try:
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/%5ETWII"
               "?range=5d&interval=1d")
        res = requests.get(url, timeout=8,
                           headers={'User-Agent': 'Mozilla/5.0'}).json()
        result = res.get("chart", {}).get("result", [])
        if not result:
            return None
        meta = result[0].get("meta", {})
        ts = result[0].get("timestamp", []) or []
        raw_closes = (result[0].get("indicators", {})
                      .get("quote", [{}])[0].get("close", []) or [])
        # 不能混用 meta.regularMarketPrice 與日K close：Yahoo 的 meta 行情有時仍
        # 停在前一筆，但日K已更新；混用會讓首頁在實際上漲日顯示前一日跌幅。
        bars = [(ts[idx] if idx < len(ts) else None, close)
                for idx, close in enumerate(raw_closes) if close is not None]
        if len(bars) < 2:
            return None
        tw_tz = timezone(timedelta(hours=8))
        last_ts, close = bars[-1]
        _previous_ts, prev = bars[-2]
        if not prev:
            return None
        bar_date = (datetime.fromtimestamp(last_ts, tw_tz).strftime("%Y%m%d")
                    if last_ts else None)
        diff = float(close) - float(prev)
        result = {
            "close": f"{float(close):,.2f}",
            "sign": "+" if diff > 0 else ("-" if diff < 0 else ""),
            "pts": f"{abs(diff):,.2f}",
            "pct": f"{diff / float(prev) * 100:+.2f}",
            "date": bar_date,
            "previous_close": f"{float(prev):,.2f}",
            "source": "Yahoo ^TWII 日K最後兩筆收盤",
            "close_is_final": False,
        }
        with _realtime_cache_lock:
            _taiex_cache["at"] = time.time()
            _taiex_cache["data"] = result
        return result
    except Exception as e:
        print(f"❌ 抓取大盤指數錯誤: {e}")
        return None


def _market_date_matches(value, expected_date):
    """首頁只接受資料日等於顯示交易日的大盤數值，避免舊快照冒充今日。"""
    if not value or not expected_date:
        return False
    try:
        parsed = date.fromisoformat(str(value).replace("/", "-")[:10])
    except ValueError:
        digits = re.sub(r"\D", "", str(value))
        if len(digits) != 8:
            return False
        try:
            parsed = datetime.strptime(digits, "%Y%m%d").date()
        except ValueError:
            return False
    return parsed == expected_date

# --- 三大法人合計買賣超金額（跟 T86 同體系的 rwd JSON API） ---
def fetch_institutional_total(day=None):
    """三大法人買賣金額；day 不給就是最近一天。回傳 total、breakdown {單位: 元}、date (YYYYMMDD)。"""
    try:
        url = "https://www.twse.com.tw/rwd/zh/fund/BFI82U"
        res = requests.get(url, params={"response": "json", **({"type": "day", "dayDate": day.strftime("%Y%m%d")} if day else {})}, timeout=10, headers={'User-Agent': 'Mozilla/5.0'}).json()
        if res.get("stat") != "OK":
            return None

        fields = res.get("fields", [])
        rows = res.get("data", [])

        def col(name, default=None):
            return fields.index(name) if name in fields else default

        name_i = col("單位名稱")
        buy_i = col("買進金額")
        sell_i = col("賣出金額")
        net_i = col("買賣差額")

        def to_int(s):
            try:
                return int(str(s).replace(",", ""))
            except (ValueError, TypeError):
                return None

        breakdown = {}
        total_net = None
        for row in rows:
            if name_i is None:
                continue
            name = row[name_i].strip()
            net_val = to_int(row[net_i]) if net_i is not None else None
            if net_val is None and buy_i is not None and sell_i is not None:
                b, s = to_int(row[buy_i]), to_int(row[sell_i])
                net_val = (b - s) if (b is not None and s is not None) else None
            if net_val is None:
                continue

            # 證交所回傳的資料本身就內含一列「合計」，直接採用它，
            # 不能把它跟其他列一起加總，否則總額會被重複計算一次。
            if "合計" in name:
                total_net = net_val
                continue

            breakdown[name] = net_val

        if not breakdown:
            return None

        # 萬一某天沒有「合計」列，才自行加總各單位
        if total_net is None:
            total_net = sum(breakdown.values())
        return {"total": total_net, "breakdown": breakdown, "date": str(res.get("date") or "")}
    except Exception as e:
        print(f"❌ 抓取法人合計金額錯誤: {e}")
        return None
