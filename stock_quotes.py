"""股價報價、股票名稱、市場別與產業。"""
import daily_gaps
import json
import os
import price_levels
import re
import requests
import threading
import time
from background_jobs import _DAILY_SNAPSHOT_DOWNLOAD_CONTEXT
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from db_core import get_db_connection, release_db_connection
from market_quotes import prefer_quote
from requests.adapters import HTTPAdapter
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from tw_calendar import (
    TW_TZ, _is_taiwan_intraday_window, _taiwan_post_close, is_twse_trading_day, taiwan_now, taiwan_today,
)


# --- 繁體中文名稱對照表（僅作為個股直接查詢時的備用名稱） ---
STOCK_NAME_MAP = {
    "2330": "台積電", "2454": "聯發科", "3661": "世芯-KY", "6669": "緯穎",
    "3037": "欣興", "2382": "廣達", "3231": "緯創", "4931": "新日興",
    "3081": "聯亞", "6442": "光聖", "3529": "力旺", "3443": "創意",
    "6173": "信昌電", "1503": "士電",
    "0050": "元大台灣50", "00981A": "主動統一台股增長",
    "009816": "凱基台灣TOP50", "8996": "高力", "2308": "台達電",
    "2383": "台光電", "3026": "禾伸堂", "2368": "金像電",
    "6223": "旺矽", "6442": "光聖"
}


def normalize_code(raw):
    """
    從輸入取出股票代號。不能只留數字——主動式ETF的第六碼是英文
    （A 為股票型、D 為債券型，例如 00981A），濾掉字母就查不到了。
    回傳大寫代號，格式不符則回傳空字串。
    """
    if not raw:
        return ""
    m = re.search(r"(\d{4,6}[A-Za-z]?)", str(raw).strip())
    return m.group(1).upper() if m else ""

# --- 穩健的股價抓取引擎 ---
# 上櫃股票要試到第二個後綴（.TWO）才抓得到，等於白白多打一次 Yahoo。
# 記住每個代號成功過的後綴，之後直接從那個開始試，上櫃股的請求數直接砍半。
# 只存在記憶體，重啟就沒了，但那只是回到原本的行為，不影響正確性。
_suffix_cache = {}

# 歷史日線（3mo）主要用於走勢、位階與技術欄位；頁面切換不應每次重抓。
# 依台灣日期與盤中／收盤時段分開快取 5 分鐘，跨日或跨時段自動使用新 key。
# 有有效的官方 MIS 報價時，get_realtime_stock 仍會覆寫最新價、漲跌幅與最後一根日線，
# 所以延長的是歷史序列快取，不是把最新官方成交價固定 5 分鐘。可用環境變數調整。
_realtime_cache = {}

# Cached quotes are refreshed while this lock is held; the bounded cache writer
# acquires it again. A primitive Lock deadlocks the report and every quote reader.
_realtime_cache_lock = threading.RLock()

REALTIME_CACHE_SECONDS = max(30, int(os.environ.get("REALTIME_CACHE_SECONDS", "300")))

# A cache TTL alone is not a memory bound: a market-wide scan can add thousands
# of fresh, long-history rows before any of them expire. Keep the web worker's
# quote cache to a strict LRU ceiling on Render's 512 MiB instance.
REALTIME_CACHE_MAX_ITEMS = min(96, max(48, int(os.environ.get("REALTIME_CACHE_MAX_ITEMS", "96"))))


def _store_realtime_cache(cache_key, data, at=None):
    """Store one quote and evict oldest rows so scan bursts cannot grow RSS unbounded."""
    stamp = time.time() if at is None else float(at)
    with _realtime_cache_lock:
        _realtime_cache.pop(cache_key, None)
        _realtime_cache[cache_key] = {"at": stamp, "data": data}
        while len(_realtime_cache) > REALTIME_CACHE_MAX_ITEMS:
            _realtime_cache.pop(next(iter(_realtime_cache)), None)

_TWSE_MIS_CACHE = {"day": None, "at": 0, "data": {}, "failure_at": 0, "unreachable_at": 0,
                    "down_at": 0}

# 收盤後逐檔補價前先看這個：剛剛才整批連不上，就不要每一檔都再等一次連線失敗。
_TWSE_MIS_UNREACHABLE_SECONDS = 30


def _mis_recently_unreachable():
    with _realtime_cache_lock:
        failed_at = float(_TWSE_MIS_CACHE.get("unreachable_at") or 0)
    return time.time() - failed_at < _TWSE_MIS_UNREACHABLE_SECONDS

# 盤中整批都連不上（連線失敗或逾時）：畫面的更新先停這麼久再試一次，不要每 30 秒白等一輪逾時。
_TWSE_MIS_DOWN_SECONDS = 300


def _mis_down_for_polling():
    """收盤後不停這麼久：正式收盤價要盡快補到。"""
    with _realtime_cache_lock:
        down_at = float(_TWSE_MIS_CACHE.get("down_at") or 0)
    return bool(down_at) and time.time() - down_at < _TWSE_MIS_DOWN_SECONDS and not _taiwan_post_close()

_TWSE_MIS_CACHE_SECONDS = 5

_TWSE_MIS_BATCH_SIZE = 20  # 持股行情優先單批；失敗時自動拆批重試

_TWSE_MIS_SESSION_LOCAL = threading.local()

# Persistent workers retain their thread-local MIS sessions/cookies between polls.
_TWSE_MIS_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="mis-quotes")


def _twse_mis_session():
    """每個行情工作執行緒各自維持 MIS session/cookie，避免每次都從零連線。"""
    session = getattr(_TWSE_MIS_SESSION_LOCAL, "session", None)
    if session is None:
        session = requests.Session()
        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=4, max_retries=0)
        session.mount("https://", adapter)
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/129 Safari/537.36",
            "Accept": "application/json,text/plain,*/*",
            "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
            "Referer": "https://mis.twse.com.tw/stock/index.jsp",
            "Connection": "keep-alive",
        })
        _TWSE_MIS_SESSION_LOCAL.session = session
        _TWSE_MIS_SESSION_LOCAL.bootstrapped = False
    # MIS 有時會因缺少初始網站 cookie 或連線狀態而拒絕行情請求。
    # 首頁初始化失敗不直接中止，仍讓 API 請求及外層重試有機會成功。
    if not getattr(_TWSE_MIS_SESSION_LOCAL, "bootstrapped", False):
        try:
            session.get("https://mis.twse.com.tw/stock/index.jsp", timeout=(2.5, 3.5))
        except Exception:
            pass
        _TWSE_MIS_SESSION_LOCAL.bootstrapped = True
    return session


def _realtime_cache_period(now=None):
    """週末沿用最近週五收盤的歷史序列快取，避免週六／日重抓同一份 Yahoo 日線。"""
    current = now if now is not None else taiwan_now()
    if current.weekday() >= 5:
        last_weekday = current.date() - timedelta(days=current.weekday() - 4)
        return last_weekday.isoformat(), "postclose"
    return current.date().isoformat(), ("postclose" if _taiwan_post_close(current) else "intraday")


def _twse_mis_quote_symbols(codes, market_suffix=None):
    # Request an explicit daily channel so the requested trading date is unambiguous.
    symbols = []
    trade_day = taiwan_today().strftime("%Y%m%d")
    for code in codes:
        suffix = market_suffix.get(code) if isinstance(market_suffix, dict) else market_suffix
        suffix = str(suffix or "").upper()
        if suffix == ".TW":
            symbols.append(f"tse_{code}.tw_{trade_day}")
        elif suffix == ".TWO":
            symbols.append(f"otc_{code}.tw_{trade_day}")
        else:
            # 未知市場才查兩種；已知市場只查一種，避免端點與結果重複。
            symbols.extend((f"tse_{code}.tw_{trade_day}", f"otc_{code}.tw_{trade_day}"))
    return symbols


def _fetch_twse_mis_quotes(codes, market_suffix=None, force_refresh=False, cache_result=True,
                           quick_mode=False, batch_size=None, single_recovery_limit=0):
    """並行批次讀取官方 TWSE MIS 當日報價；不以歷史日K補今日漲跌。"""
    codes = list(dict.fromkeys(str(code).strip() for code in (codes or []) if code))
    if not codes or taiwan_now().weekday() >= 5:
        return {}
    today = taiwan_today().isoformat()
    today_key = today.replace("-", "")
    now_epoch = time.time()
    paused = quick_mode and not single_recovery_limit and _mis_down_for_polling()
    with _realtime_cache_lock:
        if _TWSE_MIS_CACHE.get("day") != today:
            _TWSE_MIS_CACHE.update({"day": today, "at": 0, "data": {}, "failure_at": 0})
        # The positions page polls every five seconds. If MIS is unavailable,
        # repeated short-timeout retries consume request threads and amplify the
        # incident. Keep returning last valid quotes for 30s after a degraded
        # quick request, then try again automatically.
        failure_at = float(_TWSE_MIS_CACHE.get("failure_at") or 0)
        if paused or (quick_mode and not single_recovery_limit and failure_at and now_epoch - failure_at < 30):
            cached = _TWSE_MIS_CACHE.get("data") or {}
            return {c: dict(cached[c]) for c in codes
                    if c in cached and str(cached[c].get("close_date") or "").replace("-", "")[:8] == today_key}
        if (not force_refresh and now_epoch - float(_TWSE_MIS_CACHE.get("at") or 0) < _TWSE_MIS_CACHE_SECONDS):
            cached = _TWSE_MIS_CACHE.get("data") or {}
            valid_cached = {c: q for c, q in cached.items()
                            if isinstance(q, dict) and str(q.get("close_date") or "").replace("-", "")[:8] == today_key}
            # 只有「這次要求的每一檔」都在快取裡，才可以直接回傳。
            # 以前只要快取有任何一檔就 return，會把未命中的持股整批漏掉。
            if valid_cached and all(code in valid_cached for code in codes):
                return {c: dict(valid_cached[c]) for c in codes}

        # 上次整批連不上，這次只探一下通了沒，不再重試第二回。
        probing = bool(_TWSE_MIS_CACHE.get("down_at"))

    symbols = _twse_mis_quote_symbols(codes, market_suffix)
    batch_size = batch_size or _TWSE_MIS_BATCH_SIZE
    batches = [symbols[i:i + batch_size] for i in range(0, len(symbols), batch_size)]

    def request_mis_batch(batch):
        last_exc = None
        # Quick requests still get one retry for transient TLS/connection resets.
        # Portfolio refreshes use quick_mode=False and retain the more resilient 3-attempt path.
        attempts = (1 if probing else 2) if quick_mode else 3
        timeout_seconds = 3.0 if quick_mode else 4.5
        session = _twse_mis_session()
        for attempt in range(attempts):
            try:
                response = session.get(
                    "https://mis.twse.com.tw/stock/api/getStockInfo.jsp",
                    params={"ex_ch": "|".join(batch), "json": "1",
                            "_": int(time.time() * 1000)},
                    timeout=(2.5, timeout_seconds))
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or not isinstance(payload.get("msgArray"), list):
                    raise ValueError("MIS 回應缺少 msgArray")
                rtcode = str(payload.get("rtcode") or "").strip()
                if rtcode and rtcode not in ("0000", "0"):
                    raise ValueError("MIS rtcode=" + rtcode)
                with _realtime_cache_lock:
                    diag_at = float(_TWSE_MIS_CACHE.get("diagnostic_at") or 0)
                    log_payload = time.time() - diag_at >= 60
                    if log_payload:
                        _TWSE_MIS_CACHE["diagnostic_at"] = time.time()
                if log_payload:
                    rows = payload.get("msgArray") or []
                    fields = ("c", "ex", "d", "t", "z", "pz", "y")
                    print("MIS 回應診斷：requested=%s rows=%s sample=%s" % (
                        batch, len(rows), [{k: row.get(k) for k in fields}
                                           for row in rows[:20] if isinstance(row, dict)]), flush=True)
                return payload
            except Exception as exc:
                last_exc = exc
                if attempt + 1 < attempts:
                    # 退避重試，降低瞬間連線抖動／限流造成整批行情失敗的機率。
                    time.sleep(0.2 * (attempt + 1))
        # 非互動背景工作可把壞掉的大批次拆小重試；首頁快路徑不在單一股票上等待多輪。
        if not quick_mode and len(batch) > 1:
            mid = len(batch) // 2
            merged_rows = []
            for part in (batch[:mid], batch[mid:]):
                if part:
                    try:
                        merged_rows.extend((request_mis_batch(part).get("msgArray") or []))
                    except Exception:
                        pass
            if merged_rows:
                return {"msgArray": merged_rows, "rtcode": "0000"}
        raise last_exc or ValueError("MIS 回應無法解析")

    def fetch_one(batch):
        try:
            return batch, request_mis_batch(batch), None
        except Exception as exc:
            return batch, None, exc

    # 原本逐批序列等待：26 個上市／上櫃代號最多連等三次 timeout。
    # 將獨立批次並行，總等待時間接近最慢的一批，而非每批等待時間相加。
    parsed = {}
    batch_results = list(_TWSE_MIS_EXECUTOR.map(fetch_one, batches))
    unreachable = bool(batch_results) and all(
        isinstance(error, requests.exceptions.ConnectionError) for _batch, _payload, error in batch_results)
    down = bool(batch_results) and all(
        isinstance(error, (requests.exceptions.ConnectionError, requests.exceptions.Timeout))
        for _batch, _payload, error in batch_results)
    with _realtime_cache_lock:
        _TWSE_MIS_CACHE["unreachable_at"] = time.time() if unreachable else 0
        _TWSE_MIS_CACHE["down_at"] = time.time() if down else 0
    # MIS may return metadata for an entire batch but omit z/pz for most symbols.
    # Repeating that same batch does not recover the missing prices. Retry only
    # missing daily channels individually, using the same bounded session pool.
    recovery_symbols = []
    for batch, payload, error in batch_results:
        if error is not None:
            if single_recovery_limit and len(batch) > 1:
                recovery_symbols.extend(batch)
            continue
        if len(batch) <= 1:
            continue
        live_channels = set()
        for row in (payload.get("msgArray") or []):
            if not isinstance(row, dict) or str(row.get("d") or "") != today_key:
                continue
            try:
                if not (0 < float(row.get("z")) < float("inf") and
                        0 < float(row.get("y")) < float("inf")):
                    continue
            except (TypeError, ValueError):
                continue
            live_channels.add(str(row.get("ex") or "").lower() + "_" + str(row.get("c") or ""))
        recovery_symbols.extend(symbol for symbol in batch
                                if symbol.split(".tw", 1)[0] not in live_channels)
    # User-facing polling must not enqueue dozens of per-symbol retries behind the
    # four MIS workers. In quick mode, return only what the bounded batch fetch found;
    # the caller keeps its last valid display when any symbols are still missing.
    # 收盤一段時間後證交所盤後檔都有了，逐檔重試補不到新東西，只會佔住連線。
    if taiwan_now().hour < 15 and recovery_symbols and (not quick_mode or single_recovery_limit):
        with _realtime_cache_lock:
            attempts = _TWSE_MIS_CACHE.setdefault("single_attempt_at", {})
            single_batches = []
            for symbol in dict.fromkeys(recovery_symbols):
                if single_recovery_limit and len(single_batches) >= single_recovery_limit:
                    break
                if time.time() - attempts.get(symbol, 0) >= 15:
                    attempts[symbol] = time.time()
                    single_batches.append([symbol])
        batch_results.extend(_TWSE_MIS_EXECUTOR.map(fetch_one, single_batches))
    for batch, payload, error in batch_results:
        if error is not None:
            print("⚠️ TWSE MIS 行情批次失敗（%s 個市場代號）：%s" % (len(batch), type(error).__name__), flush=True)
            continue
        for item in (payload.get("msgArray") or []):
            if not isinstance(item, dict):
                continue
            code = str(item.get("c") or "").strip()
            if code not in codes or str(item.get("d") or "") != today_key:
                continue
            expected_suffix = market_suffix.get(code) if isinstance(market_suffix, dict) else market_suffix
            actual_exchange = str(item.get("ex") or "").strip().lower()
            if expected_suffix == ".TW" and actual_exchange and actual_exchange not in ("tse", "twse"):
                continue
            if expected_suffix == ".TWO" and actual_exchange and actual_exchange not in ("otc", "tpex"):
                continue

            def number(key):
                try:
                    value = str(item.get(key) or "").replace(",", "").strip()
                    return None if value in ("", "-", "--") else float(value)
                except (TypeError, ValueError):
                    return None

            # 沿用舊版 MIS 價格欄位解析：優先用今日最後成交價 z；若 MIS 只回 pz，
            # 保留它供持股市值／持股頁顯示，但標記為非今日成交，不能拿來製造今日貢獻。
            live_close = number("z")
            close = live_close if live_close is not None and live_close > 0 else number("pz")
            previous = number("y")
            if close is None or close <= 0 or previous is None or previous <= 0:
                continue
            quote_updated_at = None
            try:
                tlong_raw = str(item.get("tlong") or "").strip()
                tlong_value = int(float(tlong_raw)) if tlong_raw else 0
                if tlong_value >= 100_000_000_000:
                    quote_dt = datetime.fromtimestamp(tlong_value / 1000.0, TW_TZ)
                elif tlong_value >= 1_000_000_000:
                    quote_dt = datetime.fromtimestamp(tlong_value, TW_TZ)
                else:
                    quote_dt = None
                if quote_dt is not None and quote_dt.strftime("%Y%m%d") == today_key:
                    quote_updated_at = quote_dt.strftime("%Y-%m-%d %H:%M:%S")
            except (TypeError, ValueError, OverflowError, OSError):
                quote_updated_at = None
            trade_at = f"{item.get('d')} {item.get('t')}".strip()
            volume_lots = number("v")
            limit_up = number("u")
            limit_down = number("w")
            previous_result = parsed.get(code)
            if previous_result and previous_result.get("has_live_trade_price"):
                if not live_close or live_close <= 0:
                    continue
                if str(previous_result.get("close_time") or "") > str(item.get("t") or ""):
                    continue
            parsed[code] = {
                "close": close, "previous_close": previous,
                "pct": (close - previous) / previous * 100,
                "fetched_at": taiwan_now().strftime("%Y-%m-%d %H:%M:%S"),
                "open": number("o"),
                "high": number("h") or close, "low": number("l") or close,
                "volume": int(volume_lots * 1000) if volume_lots is not None else 0,
                "limit_up": limit_up, "limit_down": limit_down,
                "limit_known": bool(limit_up and limit_down and limit_up > 0 and limit_down > 0),
                "updated_at": quote_updated_at or trade_at,
                "quote_updated_at": quote_updated_at, "trade_at": trade_at,
                "has_live_trade_price": bool(live_close is not None and live_close > 0),
                "source": "TWSE MIS 最後成交／收盤集合競價" if _taiwan_post_close() else "TWSE MIS 盤中最後成交",
                "close_is_final": bool(_taiwan_post_close()),
                "close_date": item.get("d"), "close_time": item.get("t"),
            }

    if cache_result:
        with _realtime_cache_lock:
            existing = dict(_TWSE_MIS_CACHE.get("data") or {})
            merged = dict(existing)
            for code, quote in parsed.items():
                old_quote = merged.get(code)
                if prefer_quote(old_quote, quote):
                    merged[code] = dict(quote)
            _TWSE_MIS_CACHE.update({"day": today, "at": time.time(), "data": merged})
            _TWSE_MIS_CACHE["failure_at"] = time.time() if len(parsed) < len(codes) else 0
            todays_cache = dict(merged)
    else:
        todays_cache = dict(parsed)
        if quick_mode:
            # Even when the caller intentionally bypasses the shared quote cache, remember
            # degraded batches so polling cannot force-refresh MIS on every page tick.
            with _realtime_cache_lock:
                _TWSE_MIS_CACHE["failure_at"] = time.time() if len(parsed) < len(codes) else 0
    return {code: dict(todays_cache[code]) for code in codes
            if code in todays_cache and
            str((todays_cache[code] or {}).get("close_date") or "").replace("-", "")[:8] == today_key}


def _fetch_yahoo_intraday_backup_quotes(codes, market_suffix=None, max_age_minutes=30):
    """Fetch a labelled Yahoo 1-minute backup only during the Taiwan regular session.

    Yahoo's Taiwan feed may be delayed. This is a continuity fallback, never represented as
    official real-time MIS. A quote is eligible only when its latest 1m bar is from today,
    timestamped within max_age_minutes, and Yahoo supplies a prior-close baseline.
    """
    if not _is_taiwan_intraday_window():
        return {}
    codes = list(dict.fromkeys(str(c).strip() for c in (codes or []) if c))
    if not codes:
        return {}
    now = taiwan_now()
    today_key = now.strftime("%Y%m%d")

    def fetch_one(code):
        suffix = market_suffix.get(code) if isinstance(market_suffix, dict) else market_suffix
        suffixes = [suffix] if suffix in (".TW", ".TWO") else [
            _suffix_cache.get(code), ".TW", ".TWO"]
        seen = set()
        for candidate in suffixes:
            if candidate not in (".TW", ".TWO") or candidate in seen:
                continue
            seen.add(candidate)
            symbol = f"{code}{candidate}"
            try:
                response = requests.get(
                    f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
                    params={"range": "1d", "interval": "1m", "includePrePost": "false"},
                    headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
                    timeout=(2.5, 4.0))
                response.raise_for_status()
                payload = response.json()
                rows = ((payload.get("chart") or {}).get("result") or [])
                if not rows:
                    continue
                row = rows[0]
                meta = row.get("meta") or {}
                indicators = row.get("indicators") or {}
                quote = ((indicators.get("quote") or [{}])[0])
                timestamps = row.get("timestamp") or []
                closes = quote.get("close") or []
                highs = quote.get("high") or []
                lows = quote.get("low") or []
                volumes = quote.get("volume") or []
                previous = meta.get("chartPreviousClose") or meta.get("previousClose")
                try:
                    previous = float(previous)
                except (TypeError, ValueError):
                    previous = 0.0
                if previous <= 0:
                    continue
                candidates = []
                for index, ts in enumerate(timestamps):
                    if index >= len(closes) or closes[index] is None:
                        continue
                    try:
                        price = float(closes[index])
                    except (TypeError, ValueError):
                        continue
                    if price <= 0:
                        continue
                    bar_time = datetime.fromtimestamp(float(ts), TW_TZ)
                    if bar_time.strftime("%Y%m%d") != today_key:
                        continue
                    age = (now - bar_time).total_seconds()
                    if age < -60 or age > max(1, int(max_age_minutes)) * 60:
                        continue
                    candidates.append((bar_time, index, price))
                if not candidates:
                    continue
                bar_time, index, price = max(candidates, key=lambda item: item[0])
                high = highs[index] if index < len(highs) and highs[index] is not None else price
                low = lows[index] if index < len(lows) and lows[index] is not None else price
                volume = volumes[index] if index < len(volumes) and volumes[index] is not None else 0
                return code, {
                    "close": price, "previous_close": previous,
                    "pct": (price - previous) / previous * 100,
                    "fetched_at": now.strftime("%Y-%m-%d %H:%M:%S"),
                    "high": float(high or price), "low": float(low or price),
                    "volume": int(volume or 0),
                    "updated_at": bar_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "quote_updated_at": bar_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "trade_at": bar_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "has_live_trade_price": True,
                    "source": "Yahoo Finance 1 分 K 備援（可能延遲，非官方即時）",
                    "close_is_final": False, "close_date": today_key,
                    "close_time": bar_time.strftime("%H:%M:%S"),
                    "backup_delay_possible": True,
                }
            except Exception:
                continue
        return code, None

    parsed = {}
    with ThreadPoolExecutor(max_workers=min(6, len(codes))) as pool:
        for code, quote in pool.map(fetch_one, codes):
            if quote:
                parsed[code] = quote
    if parsed:
        print("⚠️ MIS 備援行情：Yahoo 1 分 K 有效 %s/%s 檔；資料可能延遲，已標示來源" % (
            len(parsed), len(codes)), flush=True)
    return parsed

_YAHOO_REFUSAL = {"at": 0.0}


def _note_yahoo_refusal(response):
    """Yahoo 拒絕請求（多半是短時間要太多被限流）時留一行紀錄，一分鐘最多一次。"""
    status = getattr(response, "status_code", 200)
    if status in (401, 403, 429, 999) or status >= 500:
        if time.time() - _YAHOO_REFUSAL["at"] > 60:
            print(f"⚠️ Yahoo 行情被拒絕：HTTP {status}", flush=True)
            _YAHOO_REFUSAL["at"] = time.time()


def get_realtime_stock(code, rng="3mo", market_suffix=None, force_refresh=False,
                       official_quote=None, include_mis=True, request_timeout=8,
                       cache_result=True):
    """
    rng 是 Yahoo 的資料區間。預設 3mo 足夠算位階與均線；
    持股頁要畫「買進點」時才改用 1y——持有超過三個月的部位，
    用 3mo 的序列根本涵蓋不到買進日，圖上就只能寫「買進日不在此區間內」，
    而那正是這張圖唯一比券商 App 多給的東西。
    只有需要的頁面才付這個成本，選股台掃上百檔時仍用 3mo。
    全市場背景掃描可設 cache_result=False，避免長歷史報價常駐網頁服務。
    """
    code = str(code).strip()
    stock_name = STOCK_NAME_MAP.get(code, code)

    # 日期納入 key，避免跨午夜把前一交易日的結果沿用到新的一天。
    cache_day, cache_session = _realtime_cache_period()
    cache_key = f"{code}:{rng}:{cache_day}:{cache_session}"
    now = time.time()
    with _realtime_cache_lock:
        cached = _realtime_cache.get(cache_key)
        if cached and not force_refresh and now - cached["at"] < REALTIME_CACHE_SECONDS:
            # Refresh insertion order for LRU eviction without extending
            # the freshness TTL of historical prices. The cache lock is
            # already held here.
            _realtime_cache.pop(cache_key, None)
            _realtime_cache[cache_key] = cached
            # 同一次持股／首頁請求已經先取得官方 MIS 報價時，不能讓先前的
            # Yahoo／快照快取直接返回；否則會出現「其他檔已更新、單一檔仍舊價」。
            # 已有日線技術欄位時直接以官方成交價覆寫，避免再等一次 Yahoo。
            try:
                official_close = float(official_quote.get("close")) if official_quote else None
            except (TypeError, ValueError):
                official_close = None
            if official_close and official_close > 0:
                refreshed = dict(cached["data"])
                previous_close = official_quote.get("previous_close")
                try:
                    previous_close = float(previous_close) if previous_close else None
                except (TypeError, ValueError):
                    previous_close = None
                official_pct = official_quote.get("pct")
                try:
                    official_pct = (float(official_pct) if official_pct is not None else
                                    ((official_close - previous_close) / previous_close * 100
                                     if previous_close else refreshed.get("pct", 0.0)))
                except (TypeError, ValueError):
                    official_pct = refreshed.get("pct", 0.0)
                refreshed.update({
                    "code": code, "close": official_close, "pct": official_pct,
                    "high": official_quote.get("high") or refreshed.get("high") or official_close,
                    "low": official_quote.get("low") or refreshed.get("low") or official_close,
                    "volume": official_quote.get("volume") or refreshed.get("volume") or 0,
                    "source": official_quote.get("source") or "TWSE MIS 盤中最後成交",
                    "updated_at": official_quote.get("updated_at"),
                    "fetched_at": official_quote.get("fetched_at"),
                    "close_is_final": bool(official_quote.get("close_is_final")),
                    "close_date": official_quote.get("close_date"),
                    "close_time": official_quote.get("close_time"),
                    "limit_up": official_quote.get("limit_up"),
                    "limit_down": official_quote.get("limit_down"),
                    "limit_known": bool(official_quote.get("limit_known")),
                })
                close_dates = refreshed.get("close_dates") or []
                closes = list(refreshed.get("closes") or [])
                if closes and close_dates and close_dates[-1] == taiwan_today():
                    closes[-1] = official_close
                    refreshed["closes"] = closes
                if cache_result:
                    _store_realtime_cache(cache_key, refreshed, at=now)
                return refreshed
            if official_quote is None:
                return cached["data"]

    # 已知後綴排前面試，未知就照原順序
    known = _suffix_cache.get(code)
    if market_suffix in (".TW", ".TWO"):
        suffixes = [market_suffix]
    else:
        suffixes = [known, ".TW", ".TWO"] if known else [".TW", ".TWO"]
    seen = set()
    suffixes = [s for s in suffixes if not (s in seen or seen.add(s))]

    for suffix in suffixes:
        try:
            symbol = f"{code}{suffix}"
            url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
                   f"?range={rng}&interval=1d")
            headers = {'User-Agent': 'Mozilla/5.0'}
            response = requests.get(url, headers=headers, timeout=max(2, float(request_timeout)))
            _note_yahoo_refusal(response)
            res = response.json()

            result_meta = res.get('chart', {}).get('result', [])
            if not result_meta:
                continue

            meta = result_meta[0].get('meta', {})
            timestamps = result_meta[0].get('timestamp', [])
            indicators = result_meta[0].get('indicators', {}).get('quote', [{}])[0]
            raw_opens = indicators.get('open', [])
            raw_closes = indicators.get('close', [])
            raw_highs = indicators.get('high', [])
            raw_lows = indicators.get('low', [])
            raw_volumes = indicators.get('volume', [])
            # 還原權值收盤。除權息當天股價會機械性下跌，但那不是虧損——
            # 配息進了持有人口袋。選股成效若用未還原價比較，
            # 8～9 月除權息旺季的推薦會被系統性記成虧損。
            # Yahoo 在 interval=1d 時會一併回傳 adjclose；缺漏時退回未還原價。
            try:
                raw_adjs = ((result_meta[0].get('indicators', {})
                             .get('adjclose') or [{}])[0].get('adjclose') or [])
            except (IndexError, AttributeError, TypeError):
                raw_adjs = []

            # 把「日期」跟「收盤價」配對起來，過濾掉沒有成交/資料缺失的那幾筆，
            # 同時保留正確的日期對應，不能只看陣列位置。
            tw_tz = timezone(timedelta(hours=8))
            # 統一使用既有的台灣交易日時鐘；這可避免收盤同步、快取與
            # 官方 MIS／Yahoo 日K 的「今天」判斷在測試或跨時區環境不一致。
            today_date = taiwan_today()
            bars = []
            today_raw_index = None
            filled = {**daily_gaps.fill(code, symbol, timestamps, raw_closes, today_date, requests.get),
                      **daily_gaps.last_session(meta, timestamps, indicators, today_date)}
            for i, (ts, c) in enumerate(zip(timestamps, raw_closes)):
                bar_date = datetime.fromtimestamp(ts, tw_tz).date()
                if bar_date == today_date:
                    today_raw_index = i
                if c is None and bar_date in filled:
                    c, h, l, v, o = filled[bar_date]
                    bars.append((bar_date, c, h, l, v, c, o))
                    continue
                if c is None:
                    continue
                h = raw_highs[i] if i < len(raw_highs) and raw_highs[i] is not None else c
                l = raw_lows[i] if i < len(raw_lows) and raw_lows[i] is not None else c
                v = raw_volumes[i] if i < len(raw_volumes) and raw_volumes[i] is not None else 0
                o = raw_opens[i] if i < len(raw_opens) and raw_opens[i] is not None else c
                adj = (raw_adjs[i] if i < len(raw_adjs)
                       and raw_adjs[i] is not None else c)
                bars.append((bar_date, c, h, l, v, adj, o))

            # Yahoo 長區間日線偶爾把「前一交易日」列為 null；先過濾 null 後
            # 若直接用 bars[-2]，會跳到更早一日並把當日漲幅大幅放大。
            # 只有這個明確缺值情況才以同一來源 1d 回應的 chartPreviousClose 校正，
            # 正常連續日線仍維持既有 bars[-2] 口徑，避免被舊 chartPreviousClose 影響。
            prior_raw_missing = bool(
                today_raw_index is not None and today_raw_index > 0 and
                (today_raw_index - 1 >= len(raw_closes) or
                 raw_closes[today_raw_index - 1] is None))

            # 13:30 後官方 MIS 的 z/y 優先於 Yahoo regularMarketPrice；
            # Yahoo 在收盤集合競價後可能仍停在盤中最後成交，不能拿來代表正式收盤。
            official_quote = official_quote or (
                _fetch_twse_mis_quotes([code], {code: suffix}).get(code)
                if include_mis and _taiwan_post_close() and not _mis_recently_unreachable() else None)
            # 僅官方 MIS 報價可當成「目前盤中價」。沒有官方報價時，
            # Yahoo 的 regularMarketPrice 可能是延遲／舊值，不能只因它有數字
            # 就當作今天成交價；一律退回 Yahoo 最後一根有日期的日 K，並由 UI
            # 標示為「最近交易日」。沒有任何日 K 時才保留 meta 值供資料診斷，
            # 但不得假造今天的日期。
            close = (official_quote.get("close") if official_quote else
                     (bars[-1][1] if bars else meta.get('regularMarketPrice', 0.0)))
            if not close or close == 0:
                close = bars[-1][1] if bars else 0.0

            # 判斷「日K序列」最後一筆到底是不是今天：
            # - 是今天 → 昨收 = 倒數第二筆
            # - 還停在昨天（Yahoo 資料還沒更新到今天）→ 倒數第一筆本身才是昨收，
            #   不能再往前抓倒數第二筆，不然會變成抓到前天，算出兩天以上的
            #   累積漲幅，誤標成「當日漲幅」。
            if official_quote:
                prev_close = official_quote.get("previous_close") or meta.get("chartPreviousClose", close)
                hist = bars[:-1] if bars and bars[-1][0] == today_date else bars
            elif bars and bars[-1][0] == today_date:
                prev_close = bars[-2][1] if len(bars) >= 2 else meta.get('chartPreviousClose', close)
                hist = bars[:-1]  # 計算位階時排除今天，避免今天自己抬高自己的高點
                reported = (_yahoo_reported_previous(meta) if prior_raw_missing or (
                    len(bars) >= 2 and _skips_trading_day(bars[-2][0], bars[-1][0])) else None)
                if reported:
                    prev_close = reported
                elif prior_raw_missing:
                    # 不論盤中或收盤後，只要 Yahoo 當日日K的前一筆原始 close 缺值，
                    # 都必須用同來源 chartPreviousClose 校正；否則 bars[-2] 可能跳到
                    # 前天或更早，讓正確現價配上錯誤的多日漲跌幅。
                    try:
                        prior_res = requests.get(
                            f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1d&interval=1d",
                            headers=headers, timeout=max(2, float(request_timeout))).json()
                        prior_meta = ((prior_res.get("chart", {}).get("result") or [{}])[0]
                                      .get("meta", {}))
                        verified_prev = float(prior_meta.get("chartPreviousClose") or 0)
                        if verified_prev > 0:
                            prev_close = verified_prev
                    except Exception as exc:
                        print(f"⚠️ Yahoo 前一日收盤校正失敗 {code}: {exc}")
            elif bars:
                # 序列停在昨天（或更早）——可能是盤前、假日、非交易日。
                # 若目前報價就等於最後一根K的收盤，代表這根K就是「最新收盤」，
                # 昨收要再往前一根，否則會拿自己比自己，永遠顯示 0.00%。
                if abs(close - bars[-1][1]) < 0.001 and len(bars) >= 2:
                    prev_close = bars[-2][1]
                    hist = bars[:-1]
                    if _skips_trading_day(bars[-2][0], bars[-1][0]) and bars[-1][0] in filled:
                        prev_close = _yahoo_reported_previous(meta) or prev_close
                else:
                    prev_close = bars[-1][1]
                    hist = bars
            else:
                prev_close = meta.get('chartPreviousClose', close)
                hist = []

            if not close or close == 0:
                continue

            # 盤中 MIS 暫缺時，沿用今天稍早已取得的有效報價，
            # 而不是倒退回 Yahoo 日線（那是昨收）。
            # 沒有這一段的話，同一檔會在「今日漲跌」與「昨天的數字」之間跳，
            # 首頁的貢獻清單就會每次重整都換一批成員。
            #
            # 位置很重要：必須在 pct、支撐壓力、位階、走勢序列算出來「之前」覆寫。
            # 放在後面的話，畫面顯示的是今日價，但距高點百分比與支撐卻是用昨收算的，
            # 兩個數字互相矛盾。
            sticky = None
            if official_quote and official_quote.get("updated_at"):
                _sticky_quote_put(code, float(close),
                                  official_quote.get("updated_at"),
                                  official_quote.get("source"))
            elif _is_taiwan_intraday_window():
                sticky = _sticky_quote_get(code)
                if sticky and sticky.get("close"):
                    close = float(sticky["close"])

            pct = ((close - prev_close) / prev_close) * 100 if prev_close > 0 else 0.0
            latest_bar = bars[-1] if bars else None
            high = ((official_quote.get("high") if official_quote else None) or
                    (latest_bar[2] if latest_bar else None) or close)
            low = ((official_quote.get("low") if official_quote else None) or
                   (latest_bar[3] if latest_bar else None) or close)
            volume = ((official_quote.get("volume") if official_quote else None) or
                      (latest_bar[4] if latest_bar else 0) or 0)

            # --- 位階與量能：判斷「這根K棒站在什麼位置」 ---
            h20 = [b[2] for b in hist[-20:]]
            l20 = [b[3] for b in hist[-20:]]
            h60 = [b[2] for b in hist[-60:]]
            l60 = [b[3] for b in hist[-60:]]
            c20 = [b[1] for b in hist[-20:]]
            c60 = [b[1] for b in hist[-60:]]
            v20 = [b[4] for b in hist[-20:] if b[4]]
            recent10 = hist[-10:]
            low_10d = min([b[3] for b in recent10]) if recent10 else None
            avg_price_10d = (sum(b[1] for b in recent10) / len(recent10)) if recent10 else None
            turnover_10d_billion = (sum((b[1] or 0) * (b[4] or 0) for b in recent10) / 100_000_000) if recent10 else None

            high_20d = max(h20) if h20 else None
            low_20d = min(l20) if l20 else None
            high_60d = max(h60) if h60 else None
            low_60d = min(l60) if l60 else None
            ma20 = round(sum(c20) / len(c20), 2) if c20 else None
            ma20_prev_window = [b[1] for b in hist[-21:-1]]
            ma20_prev = (sum(ma20_prev_window) / len(ma20_prev_window)) if ma20_prev_window else None
            ma60 = round(sum(c60) / len(c60), 2) if len(c60) >= 60 else None
            ma60_prev_window = [b[1] for b in hist[-61:-1]]
            ma60_prev = (sum(ma60_prev_window) / len(ma60_prev_window)) if len(ma60_prev_window) >= 60 else None
            avg_vol_20 = (sum(v20) / len(v20)) if v20 else None
            vol_ratio = round(volume / avg_vol_20, 2) if avg_vol_20 else None

            # 距離近60日高點多遠（0% 代表就在最高點，負值代表還在下方）
            pos_vs_60d_high = round((close - high_60d) / high_60d * 100, 2) if high_60d else None

            # 連續上漲／下跌天數（含今天）。
            # up_streak == 0 代表今天並非上漲，不能當成「首根上漲」；
            # 要判斷「首根上漲」必須是 up_streak == 1。
            series = [b[1] for b in hist] + [close]
            up_streak = down_streak = 0
            for i in range(len(series) - 1, 0, -1):
                if series[i] > series[i - 1]:
                    up_streak += 1
                else:
                    break
            for i in range(len(series) - 1, 0, -1):
                if series[i] < series[i - 1]:
                    down_streak += 1
                else:
                    break

            # 支撐／壓力改為「結構型」參考：局部波段高低點（pivot）＋20MA／60MA，
            # 再以相近價位聚類 (price_levels)，持股關鍵價位通知也用同一套。
            support, support_strength = price_levels.structure_level(hist, close, "support", ma20, ma60)
            resistance, resistance_strength = price_levels.structure_level(hist, close, "resistance", ma20, ma60)
            broke_support = bool(support is None)
            # 結構證據不足時才使用較弱的背景極值；不再用今日高低價乘常數製造價位。
            if support is None:
                fallback_supports = [x for x in (ma20, ma60, low_20d, low_60d) if x and x < close]
                if fallback_supports:
                    support = round(max(fallback_supports), 2)
                    support_strength = 0.5
                    broke_support = False
            if resistance is None and not (high_60d and close >= high_60d):
                fallback_resistances = [x for x in (high_20d, high_60d) if x and x > close]
                if fallback_resistances:
                    resistance = round(min(fallback_resistances), 2)
                    resistance_strength = 0.5

            _suffix_cache[code] = suffix  # 這個後綴有效，下次直接從它開始

            result = {
                "code": code,
                "name": stock_name,
                "market_observed_at": meta.get("regularMarketTime"),
                "close": float(close),
                "pct": float(pct),
                "high": float(high),
                "low": float(low),
                "volume": int(volume),
                "source": (official_quote.get("source") if official_quote else
                           (f"{sticky.get('source') or 'TWSE MIS'}（本次官方 MIS 未回傳有效報價，"
                            f"沿用今日稍早報價）" if sticky else
                            ("Yahoo Finance 今日收盤日K（官方 MIS 目前未取得有效報價；非官方即時價）"
                             if _taiwan_post_close() and bars and bars[-1][0] == today_date
                             else "Yahoo Finance 日線行情"))),
                "updated_at": (official_quote.get("updated_at") if official_quote else
                               (sticky.get("updated_at") if sticky else None)),
                "fetched_at": (official_quote.get("fetched_at") if official_quote else
                               (sticky.get("fetched_at") if sticky else None)),
                "close_is_final": bool(official_quote and official_quote.get("close_is_final")),
                "close_date": (official_quote.get("close_date") if official_quote else
                               (bars[-1][0].strftime("%Y%m%d") if bars else None)),
                "close_time": (official_quote.get("close_time") if official_quote else None),
                "limit_up": official_quote.get("limit_up") if official_quote else None,
                "limit_down": official_quote.get("limit_down") if official_quote else None,
                "limit_known": bool(official_quote and official_quote.get("limit_known")),
                "resistance": resistance,
                "support": support,
                "support_strength": support_strength,
                "resistance_strength": resistance_strength,
                # 近期支撐全數跌破時要讓顯示端說明，不能只丟一個數字
                "broke_support": broke_support,
                "high_20d": high_20d,
                "low_20d": low_20d,
                "high_60d": high_60d,
                "low_60d": low_60d,
                "ma20": ma20,
                "ma20_prev": round(ma20_prev, 2) if ma20_prev is not None else None,
                "ma60": ma60,
                "ma60_prev": round(ma60_prev, 2) if ma60_prev is not None else None,
                "low_10d": low_10d,
                "avg_price_10d": avg_price_10d,
                "turnover_10d_billion": turnover_10d_billion,
                "vol_ratio": vol_ratio,
                "pos_vs_60d_high": pos_vs_60d_high,
                "up_streak": up_streak,
                "down_streak": down_streak,
                # 收盤序列。rng 較長時這裡也會比較長，供持股頁畫走勢用；
                # 相關係數那邊會自己只取近 60 筆，不受影響。
                "closes": [b[1] for b in hist] + [float(close)],
                # 對應的日期。畫損益走勢時要靠它標出「你買在哪一天」——
                # 只有收盤價的話，圖上永遠只能寫「近 N 個交易日」，
                # 而「什麼時候發生的」正是圖能回答、數字回答不了的問題。
                "close_dates": [b[0] for b in hist] + [
                    (today_date if official_quote else (bars[-1][0] if bars else today_date))],
                "opens": [b[6] for b in hist] + [float(
                    (official_quote or {}).get("open") or
                    (raw_opens[today_raw_index] if today_raw_index is not None and today_raw_index < len(raw_opens) and raw_opens[today_raw_index] else
                     (bars[-1][6] if bars else close)))],
                # 逐日高低價，供籌碼分布把當日成交量攤到價格區間。
                # 只有收盤價的話，整天的量會全部歸在收盤那一格——
                # 一天內震盪 5% 的標的，位置就會明顯偏掉。
                "highs": [b[2] for b in hist] + [float(high or close)],
                "lows": [b[3] for b in hist] + [float(low or close)],
                # 逐日成交量，供籌碼分布估算使用。
                # 只有日總量、沒有盤中分價量，所以那是近似值——
                # 呼叫端要把限制標明出來，不能當成券商等級的籌碼分布。
                "volumes": [b[4] for b in hist] + [int(volume or 0)],
                # 還原權值序列，供選股成效計算除權息調整後的報酬。
                # 最後一筆用當前收盤：今天若已除息，Yahoo 的當日 adjclose
                # 與 close 相同，不需要再調整。
                "adj_closes": [b[5] for b in hist] + [float(close)],
            }
            if cache_result:
                _store_realtime_cache(cache_key, result, at=now)
            return result
        except Exception:
            continue
    return None


def get_realtime_stocks_bulk(codes, workers=12, rng="3mo", market_suffix=None,
                             force_refresh=False, mis_force=None, skip_mis=False,
                             request_timeout=8, quote_overrides=None,
                             cache_result=True):
    """
    並行抓多檔報價，回傳 {code: data 或 None}。

    原本是逐檔序列請求：10 檔就要等 10 次網路來回，總時間是各檔相加。
    抓報價幾乎全是「等 Yahoo 回應」，執行緒在等 I/O 時會放開 GIL，
    所以用執行緒並行是有效的（這不是 CPU 密集工作，不受 GIL 限制）。
    改成並行後總時間約等於最慢的那一檔，而不是全部相加。

    workers 刻意不開太大：同時打太多請求可能被 Yahoo 限流或拒絕，
    12 條在實務上已能把幾十檔壓進數秒內。
    """
    codes = list(dict.fromkeys(str(c).strip() for c in codes if c))
    if not codes:
        return {}
    def suffix_for(code):
        """Pick a known exchange suffix without a database round-trip."""
        explicit = market_suffix.get(code) if isinstance(market_suffix, dict) else market_suffix
        explicit = str(explicit or "").upper().strip()
        if explicit in (".TW", ".TWO"):
            return explicit
        try:
            _load_stock_info_file_cache()
        except Exception:
            pass
        market_map = _market_cache.get("map") or {}
        market = str(market_map.get(code) or "").strip().lower()
        if market in ("上市", "twse", "listed", "tw", "tse"):
            return ".TW"
        if market in ("上櫃", "上柜", "tpex", "otc", "two"):
            return ".TWO"
        known = _suffix_cache.get(code)
        return known if known in (".TW", ".TWO") else None

    # History refreshes do not need a current MIS quote. Skipping this step is important:
    # _fetch_twse_mis_quotes can wait up to 10 seconds even though its result is discarded by
    # the background history cache. User-facing quote endpoints still use MIS by default.
    official_quotes = (quote_overrides if isinstance(quote_overrides, dict) else
                       {} if skip_mis else _fetch_twse_mis_quotes(
                           codes, market_suffix={c: suffix_for(c) for c in codes} if market_suffix is None else market_suffix,
                           force_refresh=(force_refresh if mis_force is None else mis_force)))

    if len(codes) == 1:  # 只有一檔就不必付出開執行緒池的成本
        return {codes[0]: get_realtime_stock(
            codes[0], rng, market_suffix=suffix_for(codes[0]),
            force_refresh=force_refresh,
            official_quote=official_quotes.get(codes[0]), include_mis=not skip_mis,
            request_timeout=request_timeout, cache_result=cache_result)}

    def safe_fetch(c):
        # 單檔失敗不能拖垮整批，一律吞掉例外回 None，交由呼叫端顯示「查無行情」
        try:
            return get_realtime_stock(
                c, rng, market_suffix=suffix_for(c),
                force_refresh=force_refresh,
                official_quote=official_quotes.get(c), include_mis=not skip_mis,
                request_timeout=request_timeout, cache_result=cache_result)
        except Exception as e:
            print(f"⚠️ 並行抓取失敗 {c}: {e}")
            return None

    if getattr(_DAILY_SNAPSHOT_DOWNLOAD_CONTEXT, "serial", False):
        workers = 1
    with ThreadPoolExecutor(max_workers=min(workers, len(codes))) as ex:
        return dict(zip(codes, ex.map(safe_fetch, codes)))

_RADAR_SPARK_CACHE = {"at": 0, "day": None, "data": {}}

_RADAR_SPARK_CACHE_LOCK = threading.Lock()

RADAR_SPARK_CACHE_SECONDS = 15

# Yahoo spark 實測單次最多約 20 個 symbols；依 market map 選單一後綴，
# 只有未知市場代號才雙後綴，避免超過端點上限造成整批 400。
RADAR_SPARK_BATCH_SIZE = 20

# A full-market intraday scan can fan out to hundreds of Yahoo spark batches.
# Keep one request in flight on Render's 512 MiB web instance; the scan
# remains complete, but it no longer spikes memory with a dozen concurrent
# responses while normal page requests are being served.
RADAR_SPARK_MAX_WORKERS = 1


def _skips_trading_day(before, after):
    """兩根日線中間是否漏了交易日（週末、休市不算漏）。"""
    day = before + timedelta(days=1)
    while day < after:
        if day.weekday() < 5 and is_twse_trading_day(day):
            return True
        day += timedelta(days=1)
    return False


def _yahoo_reported_previous(meta):
    """Yahoo 日線漏一天時，用它自己報的當日漲跌幅回推昨收；沒有就回 None。"""
    try:
        price, pct = float(meta["regularMarketPrice"]), float(meta["regularMarketChangePercent"])
    except (KeyError, TypeError, ValueError):
        return None
    return round(price / (1 + pct / 100), 2) if price > 0 and pct > -100 else None


def _fetch_yahoo_spark_bulk(codes, rng="3mo", force_refresh=False,
                            market_map=None, include_history=True, cache_result=True, workers=None, timeout=15):
    """用 Yahoo spark 分批取全市場輕量即時報價；完整技術欄位再由候選股補抓。

    market_map 來自 stock_info 的官方市場欄位；能判斷上市／上櫃時只送一個
    Yahoo 後綴，未知代號才送雙後綴，並把每個 HTTP 批次控制在端點可接受上限。
    """
    codes = list(dict.fromkeys(str(code).strip().upper() for code in codes
                              if re.fullmatch(r"\d{4}", str(code).strip())))
    if not codes:
        return {}
    cache_day = taiwan_now().date().isoformat()
    now = time.time()
    with _RADAR_SPARK_CACHE_LOCK:
        if (cache_result and include_history and not force_refresh and _RADAR_SPARK_CACHE.get("day") == cache_day and
                now - _RADAR_SPARK_CACHE.get("at", 0) < RADAR_SPARK_CACHE_SECONDS):
            cached = _RADAR_SPARK_CACHE.get("data") or {}
            return {code: cached[code] for code in codes if code in cached}

    market_map = market_map or {}
    symbols = []
    for code in codes:
        market = str(market_map.get(code) or "").strip().lower()
        if market in ("上市", "twse", "listed", "tw"):
            symbols.append(f"{code}.TW")
        elif market in ("上櫃", "上柜", "tpex", "otc", "two"):
            symbols.append(f"{code}.TWO")
        else:
            # 舊 stock_info 或測試資料沒有 market 時保留正確性，但只讓這一檔
            # 佔兩個 symbols，不會把整批無條件加倍。
            symbols.extend((f"{code}.TW", f"{code}.TWO"))
    batches = [symbols[index:index + RADAR_SPARK_BATCH_SIZE]
               for index in range(0, len(symbols), RADAR_SPARK_BATCH_SIZE)]

    def fetch_batch(batch_symbols):
        symbols_param = ",".join(batch_symbols)
        try:
            response = requests.get(
                "https://query1.finance.yahoo.com/v7/finance/spark",
                params={"symbols": symbols_param, "range": rng, "interval": "1d"},
                headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
            response.raise_for_status()
            payload = response.json().get("spark", {}).get("result") or []
        except Exception as exc:
            print(f"⚠️ Yahoo spark 批次行情失敗（{len(batch_symbols)} 個 symbols）: {exc}")
            return {}
        parsed = {}
        for item in payload:
            response_list = item.get("response") or []
            if not response_list:
                continue
            raw = response_list[0] or {}
            symbol = str(item.get("symbol") or raw.get("meta", {}).get("symbol") or "")
            match = re.match(r"^(\d{4})\.(?:TW|TWO)$", symbol.upper())
            if not match:
                continue
            code = match.group(1)
            meta = raw.get("meta") or {}
            quote = ((raw.get("indicators") or {}).get("quote") or [{}])[0] or {}
            raw_closes = quote.get("close") or []
            raw_timestamps = raw.get("timestamp") or []
            closes = []
            timestamps = []
            previous_from_series = None
            latest_from_series = None
            seen_days = []
            for idx, value in enumerate(raw_closes):
                try:
                    px = float(value)
                except (TypeError, ValueError):
                    continue
                if px <= 0:
                    continue
                previous_from_series, latest_from_series = latest_from_series, px
                if idx < len(raw_timestamps) and raw_timestamps[idx]:
                    seen_days.append(datetime.fromtimestamp(int(raw_timestamps[idx]), TW_TZ).date())
                if include_history:
                    closes.append(px)
                    try:
                        ts = int(raw_timestamps[idx]) if idx < len(raw_timestamps) and raw_timestamps[idx] is not None else None
                    except (TypeError, ValueError):
                        ts = None
                    timestamps.append(ts)
            close = meta.get("regularMarketPrice") or latest_from_series
            # chartPreviousClose 在部分台股商品會落到較早的調整基準，
            # 造成 1709／2605 等即時漲幅被放大，雷達便會錯誤排除或誤判。
            # 只要有最近兩個實際日線收盤，使用 closes[-2] 作為今日漲跌基準。
            previous = previous_from_series if previous_from_series is not None else meta.get("chartPreviousClose")
            if len(seen_days) >= 2 and _skips_trading_day(*seen_days[-2:]):
                previous = _yahoo_reported_previous(meta) or previous
            if close is None or previous in (None, 0):
                continue
            volume = meta.get("regularMarketVolume") or 0
            try:
                close = float(close)
                previous = float(previous)
                volume = int(float(volume or 0))
            except (TypeError, ValueError):
                continue
            # 若極少數代號同時回傳兩個市場後綴，優先採上市結果，
            # 不讓回應順序決定結果；一般股票只會命中其中一個。
            if code in parsed and symbol.upper().endswith(".TWO"):
                continue
            parsed_item = {
                "close": close,
                "pct": (close - previous) / previous * 100,
                "volume": volume,
                "previous_close": previous,
                "updated_at": meta.get("regularMarketTime"),
                # spark 是盤中／輕量行情，不共享個股收盤 MIS 變數；
                # 這裡不能引用 get_realtime_stock 作用域內的 official_quote 或 today_date。
                "source": "Yahoo spark 批次行情",
                "close_is_final": False,
                "close_date": None,
                "close_time": None,
            }
            if include_history:
                # 策略研究室使用完整序列計算 60/120D 動能與波動。
                parsed_item["closes"] = closes
                parsed_item["timestamps"] = timestamps
            parsed[code] = parsed_item
        return parsed

    parsed = {}
    max_workers = int(workers or RADAR_SPARK_MAX_WORKERS)
    with ThreadPoolExecutor(max_workers=min(max_workers, len(batches))) as executor:
        futures = [executor.submit(fetch_batch, batch) for batch in batches]
        for future in futures:
            parsed.update(future.result())

    if include_history and cache_result:
        with _RADAR_SPARK_CACHE_LOCK:
            _RADAR_SPARK_CACHE.update({"at": time.time(), "day": cache_day, "data": parsed})
    return parsed

# --- 產業別代碼對照（TWSE t187ap03_L 的「產業別」欄位是代碼，不是文字） ---
INDUSTRY_NAME_MAP = {
    "01": "水泥工業", "02": "食品工業", "03": "塑膠工業", "04": "紡織纖維",
    "05": "電機機械", "06": "電器電纜", "07": "化學生技醫療", "08": "玻璃陶瓷",
    "09": "造紙工業", "10": "鋼鐵工業", "11": "橡膠工業", "12": "汽車工業",
    "13": "電子工業", "14": "建材營造", "15": "航運業", "16": "觀光餐旅",
    "17": "金融保險", "18": "貿易百貨", "19": "綜合", "20": "其他",
    "21": "化學工業", "22": "生技醫療業", "23": "油電燃氣業", "24": "半導體業",
    "25": "電腦及週邊設備業", "26": "光電業", "27": "通信網路業", "28": "電子零組件業",
    "29": "電子通路業", "30": "資訊服務業", "31": "其他電子業", "32": "文化創意業",
    "33": "農業科技業", "34": "電子商務", "35": "綠能環保", "36": "數位雲端",
    "37": "運動休閒", "38": "居家生活",
}


def is_financial(code, ind_map):
    """
    是否為金融保險業（產業代碼 17）。
    務必 strip()：資料庫存進來的代碼可能帶空白，
    顯示用的 industry_name() 有 strip 而過濾條件沒有的話，
    就會出現「畫面顯示金融保險、卻沒被排除」的矛盾。
    """
    raw = ind_map.get(str(code).strip())
    return bool(raw) and str(raw).strip().zfill(2) == "17"


def industry_name(code):
    """把產業別代碼轉成中文名稱；查不到就回傳原代碼，不會讓資料消失。"""
    code = str(code).strip().zfill(2)
    return INDUSTRY_NAME_MAP.get(code, f"未知類別({code})")

_industry_cache = {"map": None}

_name_cache = {"map": None}

_market_cache = {"map": None}

_STOCK_INFO_FILE_CACHE = "/tmp/stock_bot_stock_info_cache.json"

_STOCK_INFO_FILE_CACHE_TTL = 86400

_stock_info_file_lock = threading.Lock()

_stock_info_file_loaded_mtime = 0.0


def _load_stock_info_file_cache():
    """跨 Gunicorn worker 重用已由資料庫／warmup 產生的真實 stock_info 快照。"""
    global _stock_info_file_loaded_mtime
    with _stock_info_file_lock:
        try:
            file_mtime = os.path.getmtime(_STOCK_INFO_FILE_CACHE)
            if time.time() - file_mtime > _STOCK_INFO_FILE_CACHE_TTL:
                return
            # worker 可能在 warmup 寫檔前就已處理過第一次請求；
            # 只要檔案 mtime 變新，就再次載入，不讓一次未命中永久卡住。
            if file_mtime <= _stock_info_file_loaded_mtime:
                return
            with open(_STOCK_INFO_FILE_CACHE, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            names = payload.get("names") or {}
            industries = payload.get("industries") or {}
            markets = payload.get("markets") or {}
            if names:
                _name_cache["map"] = names
            if industries:
                _industry_cache["map"] = industries
            if markets:
                _market_cache["map"] = markets
            _stock_info_file_loaded_mtime = file_mtime
        except FileNotFoundError:
            return
        except Exception as exc:
            print(f"⚠️ 讀取 stock_info 檔案快取失敗: {exc}")


def _write_stock_info_file_cache():
    """以原子替換寫入 stock_info 快照，避免 worker 讀到半份 JSON。"""
    payload = {"names": _name_cache.get("map") or {},
               "industries": _industry_cache.get("map") or {},
               "markets": _market_cache.get("map") or {},
               "saved_at": taiwan_now().isoformat()}
    temp_path = _STOCK_INFO_FILE_CACHE + f".{os.getpid()}.tmp"
    try:
        with _stock_info_file_lock:
            with open(temp_path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
            os.replace(temp_path, _STOCK_INFO_FILE_CACHE)
    except Exception as exc:
        print(f"⚠️ 寫入 stock_info 檔案快取失敗: {exc}")
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except OSError:
            pass


def _stock_info_from_shared_snapshot():
    snapshot = _load_shared_data_snapshot("stock_info_map")
    if not snapshot:
        return False
    payload = snapshot.get("payload") or {}
    names = payload.get("names") or {}
    industries = payload.get("industries") or {}
    markets = payload.get("markets") or {}
    if names:
        _name_cache["map"] = names
    if industries:
        _industry_cache["map"] = industries
    if markets:
        _market_cache["map"] = markets
    loaded = bool(names or industries or markets)
    if loaded:
        print(f"⚡ stock_info 改讀 Supabase 快照（{snapshot.get('data_date') or '未標日期'}）")
    return loaded


def get_name_map(force_reload=False):
    """
    代號→公司名稱。來自 stock_info（含上市、上櫃、興櫃），
    比程式裡那份只有十幾檔的寫死對照表完整得多。
    """
    _load_stock_info_file_cache()
    if _name_cache["map"] is not None and not force_reload:
        return _name_cache["map"]
    if not force_reload and _stock_info_from_shared_snapshot():
        if _name_cache.get("map") is not None:
            return _name_cache["map"]
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT code, name FROM stock_info WHERE name IS NOT NULL AND name <> ''")
        _name_cache["map"] = {c: n for c, n in cursor.fetchall()}
        cursor.close()
        _write_stock_info_file_cache()
        _save_shared_data_snapshot(
            "stock_info_map",
            {"names": _name_cache.get("map") or {},
             "industries": _industry_cache.get("map") or {},
             "markets": _market_cache.get("map") or {}},
            data_date=taiwan_today(),
            source_meta={"source": "stock_info", "kind": "names"},
        )
        return _name_cache["map"]
    except Exception as e:
        print(f"❌ 讀取名稱對照失敗: {e}")
        return {}
    finally:
        release_db_connection(conn)


def short_company_name(name):
    """
    公司全名太長不適合列表顯示（例：昕力資訊股份有限公司）。
    有簡稱就用簡稱；只有全名時去掉常見的組織型態後綴。
    """
    if not name:
        return name
    n = str(name).strip()
    for suffix in ("股份有限公司", "有限公司", "股份公司", "公司"):
        if n.endswith(suffix) and len(n) > len(suffix):
            n = n[: -len(suffix)]
            break
    return n.strip()


def stock_display_name(code, inst_data=None, fallback=None):
    """
    取得顯示名稱，優先序：當日法人資料 → stock_info → 寫死對照表 → 代號。
    興櫃股票不在法人資料裡，所以 stock_info 這層很重要。
    """
    code = str(code).strip()
    if inst_data:
        n = inst_data.get(code, {}).get("name")
        if n:
            return n
    n = get_name_map().get(code)
    if n:
        return short_company_name(n)
    return fallback or STOCK_NAME_MAP.get(code, code)


def get_industry_map(force_reload=False):
    """回傳 {代號: 產業別}。讀一次就快取在記憶體，並跨 worker 重用快照。"""
    _load_stock_info_file_cache()
    if _industry_cache["map"] is not None and not force_reload:
        return _industry_cache["map"]
    if not force_reload and _stock_info_from_shared_snapshot():
        if _industry_cache.get("map") is not None:
            return _industry_cache["map"]
    conn = get_db_connection()

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT code, industry FROM stock_info WHERE industry IS NOT NULL AND industry <> ''")
        rows = cursor.fetchall()
        cursor.close()
        _industry_cache["map"] = {code: ind for code, ind in rows}
        _write_stock_info_file_cache()
        _save_shared_data_snapshot(
            "stock_info_map",
            {"names": _name_cache.get("map") or {},
             "industries": _industry_cache.get("map") or {},
             "markets": _market_cache.get("map") or {}},
            data_date=taiwan_today(),
            source_meta={"source": "stock_info", "kind": "industries"},
        )
        return _industry_cache["map"]
    except Exception as e:
        print(f"❌ 讀取產業別失敗: {e}")
        return {}
    finally:
        release_db_connection(conn)


def get_market_map(force_reload=False):
    """回傳 {代號: 市場}，供即時行情選擇正確的 Yahoo 後綴。"""
    _load_stock_info_file_cache()
    if _market_cache["map"] is not None and not force_reload:
        return _market_cache["map"]
    if not force_reload and _stock_info_from_shared_snapshot():
        if _market_cache.get("map") is not None:
            return _market_cache["map"]
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT code, market FROM stock_info WHERE market IS NOT NULL AND market <> ''")
        _market_cache["map"] = {str(code).strip(): str(market).strip()
                                 for code, market in cursor.fetchall()}
        cursor.close()
        _write_stock_info_file_cache()
        _save_shared_data_snapshot(
            "stock_info_map",
            {"names": _name_cache.get("map") or {},
             "industries": _industry_cache.get("map") or {},
             "markets": _market_cache.get("map") or {}},
            data_date=taiwan_today(),
            source_meta={"source": "stock_info", "kind": "markets"},
        )
        return _market_cache["map"]
    except Exception as e:
        print(f"❌ 讀取市場別失敗: {e}")
        return {}
    finally:
        release_db_connection(conn)

# 今日已成功取得過官方盤中報價的標的。
#
# MIS 是逐檔回報，同一分鐘內不同次請求拿到的標的可能不一樣。
# 沒拿到的會退回 Yahoo 日線（那是昨收），於是同一檔在畫面上
# 一下有今日漲跌、一下變昨天的——實測同一分鐘兩次載入，
# 首頁正貢獻從 4 檔變 2 檔，旺矽、緯穎、禾伸堂整批消失。
#
# 這裡記住「今天已經拿到過的最後有效報價」，之後 MIS 暫缺時沿用它，
# 而不是倒退回昨收。日期換了就整批清空，不會把昨天的沿用到今天。
_STICKY_QUOTE_LOCK = threading.Lock()

_STICKY_QUOTES = {}

_STICKY_QUOTE_DAY = {"day": None}


def _sticky_quote_get(code):
    """取回今天已記住的報價；跨日會自動失效。"""
    today = taiwan_today().isoformat()
    with _STICKY_QUOTE_LOCK:
        if _STICKY_QUOTE_DAY["day"] != today:
            return None
        return _STICKY_QUOTES.get(str(code).strip())


def _sticky_quote_put(code, close, updated_at, source):
    """
    記下今天的有效收盤價。日期一換就先清空，避免沿用昨天的數字。

    只存收盤價不存漲跌幅：漲跌幅要拿當下的昨收去算，
    存起來之後若昨收基準有調整（例如除權），沿用舊的 pct 就會錯。
    """
    today = taiwan_today().isoformat()
    with _STICKY_QUOTE_LOCK:
        if _STICKY_QUOTE_DAY["day"] != today:
            _STICKY_QUOTES.clear()
            _STICKY_QUOTE_DAY["day"] = today
        _STICKY_QUOTES[str(code).strip()] = {
            "close": close, "updated_at": updated_at, "source": source,
        }

import market_scan_memory
market_scan_memory.register(globals())
