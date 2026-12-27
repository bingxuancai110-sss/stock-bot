"""日線、大盤歷史與交易日計算。"""
import demo_mode
import math
import requests
import time
import zlib
from datetime import date, datetime, timedelta, timezone
from shared_snapshots import (
    _load_shared_data_snapshot, _load_shared_data_snapshots_bulk, _save_shared_data_snapshot,
)
from stock_quotes import _TWSE_MIS_CACHE, _realtime_cache_lock, get_realtime_stocks_bulk
from tw_calendar import TW_TZ, _is_taiwan_intraday_window, is_twse_trading_day, taiwan_now, taiwan_today
from urllib.parse import quote



def trading_days_since(start, end=None):
    """從 start 的「下一個交易日」數到 end（含）共幾個交易日；推薦後第幾個交易日用它算，
    不是日曆天（週末、連假不算）。日曆查不到時退回只排除週六日。"""
    end = end or taiwan_today()
    if not isinstance(start, date) or start >= end:
        return 0
    count, day = 0, start
    for _ in range(800):
        day += timedelta(days=1)
        if day > end:
            break
        try:
            open_day = is_twse_trading_day(day)
        except Exception:
            open_day = day.weekday() < 5
        if open_day:
            count += 1
    return count


def last_closed_session(ready=(13, 45), now=None):
    """最近一個已經過了 ready 的交易日；休市日和收盤前就是上一個交易日。"""
    now = now or taiwan_now()
    day = now.date()
    if is_twse_trading_day(day) and (now.hour, now.minute) < ready:
        day -= timedelta(days=1)
    for _ in range(30):
        if is_twse_trading_day(day):
            break
        day -= timedelta(days=1)
    return day


def saved_after_last_close(saved_at, ready=(13, 45), now=None):
    """saved_at（秒）存的內容，是不是上一個交易日 ready 之後才算的，而且到現在還沒再開盤。

    晚上存好的收盤內容，到隔天 09:00 開盤前（或整個連假）都不會變，不必重算。
    """
    now = now or taiwan_now()
    if (9, 0) <= (now.hour, now.minute) < ready and is_twse_trading_day(now.date()):
        return False
    day = last_closed_session(ready, now)
    boundary = datetime(day.year, day.month, day.day, *ready, tzinfo=TW_TZ)
    return float(saved_at or 0) >= boundary.timestamp()


def next_taiwan_trading_day(source_date):
    """取得下一個真正的台股交易日，不只跳過週末，也跳過 TWSE 休市日。"""
    d = source_date + timedelta(days=1)
    while not is_twse_trading_day(d):
        d += timedelta(days=1)
    return d

_DEMO_HISTORY = {"at": 0.0, "rows": []}


def _demo_portfolio_history():
    """示範持股的每日市值；六小時算一次，抓不到就沿用上次的。"""
    if time.monotonic() - _DEMO_HISTORY["at"] > (6 * 3600 if _DEMO_HISTORY["rows"] else 300) or not _DEMO_HISTORY["at"]:
        _DEMO_HISTORY["at"] = time.monotonic()
        try:
            bars = {row["code"]: _daily_bars().get(row["code"]) for row in demo_mode.positions()}
            _DEMO_HISTORY["rows"] = demo_mode.history(bars, dict(_fetch_taiex_history("1y"))) or _DEMO_HISTORY["rows"]
        except Exception as exc:
            print(f"⚠️ 示範持股走勢讀取失敗: {type(exc).__name__}")
    return _DEMO_HISTORY["rows"]


def _cached_mis_quotes(codes):
    """記憶體裡今天已有的證交所即時報價；不連網。

    新加坡主機常連不上 MIS，每次都要等 4 秒以上才放棄。列表走勢與內頁 K 線
    只需要日線，所以有現成的即時價就用，沒有就直接用 Yahoo 日線，不為它等。
    盤中只收兩分鐘內抓到的成交價，免得用舊價蓋掉 Yahoo 比較新的那一根。
    """
    today = taiwan_today().isoformat().replace("-", "")
    fresh = (taiwan_now() - timedelta(seconds=120)).strftime("%Y-%m-%d %H:%M:%S")
    with _realtime_cache_lock:
        saved = _TWSE_MIS_CACHE.get("data") or {}
        return {code: dict(saved[code]) for code in codes
                if isinstance(saved.get(code), dict) and saved[code].get("has_live_trade_price")
                and str(saved[code].get("close_date") or "").replace("-", "")[:8] == today
                and (saved[code].get("close_is_final") or str(saved[code].get("fetched_at") or "") >= fresh)}


def _daily_bars():
    """各內頁共用的一年日線（daily_bars.DailyBars）；第一次用到才建立。"""
    global _DAILY_BARS
    if _DAILY_BARS is None:
        from daily_bars import DailyBars
        _DAILY_BARS = DailyBars(
            fetch=lambda code: (get_realtime_stocks_bulk(
                [code], rng="1y", skip_mis=True, cache_result=False,
                quote_overrides=_cached_mis_quotes([code])) or {}).get(code),
            load=lambda code: (_load_shared_data_snapshot("daily_bars:" + code, 14 * 86400) or {}).get("payload"),
            save=lambda code, text, day: _save_shared_data_snapshot("daily_bars:" + code, text, data_date=day),
            ttl=lambda: 60 if _is_taiwan_intraday_window() else 600)
    return _DAILY_BARS

_DAILY_BARS = None


def _fill_taiex_gaps(pairs):
    from taiex_market_data import fill_missing
    return fill_missing(pairs, _load_shared_data_snapshot, taiwan_today())


def _fetch_taiex_history(rng="2y"):
    """取得與 ETF 價格同口徑的加權指數日收盤序列；失敗就回傳空清單。"""
    try:
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/%5ETWII"
               f"?range={quote(str(rng), safe='')}&interval=1d")
        response = requests.get(url, timeout=10,
                                headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        result = (response.json().get("chart", {}).get("result") or [None])[0]
        if not result:
            return []
        timestamps = result.get("timestamp") or []
        closes = ((result.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        tw_tz = timezone(timedelta(hours=8))
        pairs, seen = [], set()
        for timestamp, raw_close in zip(timestamps, closes):
            try:
                parsed = datetime.fromtimestamp(timestamp, tw_tz).date()
                close = float(raw_close)
            except (TypeError, ValueError, OSError):
                continue
            if close <= 0 or parsed in seen:
                continue
            seen.add(parsed)
            pairs.append((parsed, close))
        return _fill_taiex_gaps(sorted(pairs, key=lambda item: item[0]))
    except Exception as exc:
        print(f"⚠️ 取得 ETF 排名大盤序列失敗: {exc}")
        return []


def _etf_lookup_market(days, symbols, read_snapshot=None, *, archive_max_age=120 * 86400, benchmark=None):
    from active_etf_tracker import day_text, number
    from industry_map import ARCHIVE_PREFIX
    from industry_map_store import IndustryStore

    read_snapshot = read_snapshot or _load_shared_data_snapshot
    markets = ("twse", "tpex")
    keys = [f"{ARCHIVE_PREFIX}{market}:{day}" for day in days for market in markets]
    results = {symbol: {} for symbol in symbols}
    for key, snapshot in _load_shared_data_snapshots_bulk(keys, max_age_seconds=archive_max_age).items():
        day = key.rsplit(":", 1)[-1]
        if not snapshot or str(snapshot.get("data_date"))[:10] != day:
            continue
        try:
            payload = IndustryStore.unpack(snapshot["payload"])
        except (KeyError, TypeError, ValueError, zlib.error):
            continue
        if not isinstance(payload, dict) or payload.get("day") != day:
            continue
        if benchmark is not None and key.startswith(f"{ARCHIVE_PREFIX}twse:"):
            benchmark[day] = number(payload.get("benchmark"))
        for symbol, row in (payload.get("quotes") or {}).items():
            if symbol in results:
                results[symbol][day] = row
    for market in markets:
        snapshot = (read_snapshot(f"official_daily_close_quotes:{market}") or {}).get("payload") or {}
        day = day_text(snapshot.get("day"))
        if day not in days:
            continue
        for symbol, row in (snapshot.get("quotes") or {}).items():
            if symbol not in results or day in results[symbol]:
                continue
            if row.get("close_is_final") is not True or day_text(row.get("close_date")) != day:
                continue
            close, pct = number(row.get("close")), number(row.get("pct"))
            if close and close > 0 and pct is not None:
                results[symbol][day] = [pct, close, number(row.get("volume")),
                                        number(row.get("turnover")), number(row.get("issued_shares"))]
    return results


def _workbench_number(value, digits=2):
    """將既有快照中的數值安全轉為 JSON 欄位；未知值保留 None，不以 0 冒充。"""
    try:
        value = float(value)
        if not math.isfinite(value):
            return None
        return round(value, digits)
    except (TypeError, ValueError):
        return None
