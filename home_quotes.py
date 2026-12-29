"""今日損益：持股報價、當日貢獻與收盤定格。"""
import threading
import time
from datetime import datetime
from market_index import (
    TAIEX_INTRADAY_MAX_AGE_SECONDS, _fetch_official_daily_close_quotes, _taiex_intraday_cache,
    fetch_taiex_intraday, fetch_taiex_official_close,
)
from market_quotes import prefer_quote
from position_records import _position_change_date, get_position_change_logs, get_realized_trades
from positions_store import get_positions, merge_positions
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import (
    _fetch_twse_mis_quotes, _fetch_yahoo_intraday_backup_quotes, _load_stock_info_file_cache,
    _market_cache, _realtime_cache_lock, _suffix_cache, stock_display_name,
)
from tw_calendar import TW_TZ, _is_taiwan_intraday_window, _taiwan_post_close, taiwan_now, taiwan_today



def _build_daily_pretrade_exposure(holdings, price_map, today_logs, inst_data=None):
    """建立首頁「今日貢獻」的實際日內曝險。

    重要口徑：
    1. 沒有今日交易的股票：沿用「前收 → 今日價」× 日初權重。
    2. 今日有交易：依交易先後把價格區間切開。交易前的股數只算到成交價；
       買進後新增的股數從成交價開始算；賣出後已不持有的股數不再吃後面的跌幅。
    3. 因為目前操作日誌只有成交價、日期與 created_at，沒有逐筆分時行情，
       日內區間以「前收／成交價／目前價」這些可驗證價格切段，不假裝知道成交
       前後每一秒的真實價格路徑。

    回傳除了既有欄位外，新增 contribution_pct（對整體組合的百分點貢獻）。
    renderer 應優先使用它，不再把「目前／操作前權重 × 今日收盤漲跌」套在
    已經賣掉的部位上。
    """
    calendar_today = taiwan_today()
    inst_data = inst_data or {}
    holding_by_code = {
        str(item.get("code") or "").strip(): item
        for item in (holdings or []) if item.get("code")
    }
    current_shares = {
        code: int(item.get("shares") or 0)
        for code, item in holding_by_code.items()
    }

    logs_by_code = {}
    for raw in today_logs or []:
        if _position_change_date(raw.get("trade_date")) != calendar_today:
            continue
        code = str(raw.get("code") or "").strip()
        delta = int(raw.get("shares_delta") or 0)
        # 除權息／分割自動調整股數不是買賣，不能當成「今天才買」。
        if not code or delta == 0 or raw.get("source") == "exright":
            continue
        # created_at 是目前唯一可用的日內順序；若舊資料沒有，就退回 id。
        logs_by_code.setdefault(code, []).append(raw)
    for code in logs_by_code:
        logs_by_code[code].sort(key=lambda x: (
            str(x.get("created_at") or ""), int(x.get("id") or 0)))

    all_codes = set(holding_by_code) | set(logs_by_code)
    opening_shares = {}
    for code in all_codes:
        net_delta = sum(int(x.get("shares_delta") or 0) for x in logs_by_code.get(code, []))
        opening_shares[code] = max(0, int(current_shares.get(code, 0)) - net_delta)

    def quote_for(code):
        holding = holding_by_code.get(code)
        return ((price_map or {}).get(code) or
                ((holding or {}).get("price") if holding else None) or {})

    def prior_close_for(code):
        q = quote_for(code)
        try:
            close = float(q.get("close"))
            pct = float(q.get("pct"))
            if abs(1 + pct / 100) < 1e-12:
                return None
            value = close / (1 + pct / 100)
            return value if value > 0 else None
        except (TypeError, ValueError, ZeroDivisionError):
            return None

    # 日初組合市值：只用日初仍存在的部位；今天新買的部位不進入分母。
    opening_values = {}
    for code, shares in opening_shares.items():
        if shares <= 0:
            continue
        prev = prior_close_for(code)
        if prev is not None:
            opening_values[code] = prev * shares
    opening_total_value = sum(opening_values.values())

    rows = []
    for code in sorted(all_codes):
        holding = holding_by_code.get(code)
        q = quote_for(code)
        pct = q.get("pct")
        try:
            pct_num = float(pct) if pct is not None else None
        except (TypeError, ValueError):
            pct_num = None
        current = int(current_shares.get(code, 0))
        opening = int(opening_shares.get(code, 0))
        logs = logs_by_code.get(code, [])
        prev = prior_close_for(code)
        try:
            current_price = float(q.get("close"))
        except (TypeError, ValueError):
            current_price = None

        contribution_value = None
        basis = "current"
        basis_available = True
        if prev is not None and current_price is not None:
            if not logs:
                contribution_value = opening * (current_price - prev)
                basis = "current"
            else:
                # 以交易成交價作為日內切點。若某筆沒有成交價，無法安全切段，
                # 改用日初曝險並標記 fallback，避免製造精確假象。
                if any(x.get("trade_price") is None for x in logs):
                    contribution_value = opening * (current_price - prev)
                    basis = "current_fallback"
                    basis_available = False
                else:
                    held = opening
                    ref_price = prev
                    contribution_value = 0.0
                    for log in logs:
                        trade_price = float(log.get("trade_price"))
                        # 交易前持有的股數，承擔 ref_price → 成交價。
                        contribution_value += held * (trade_price - ref_price)
                        delta = int(log.get("shares_delta") or 0)
                        held = max(0, held + delta)
                        ref_price = trade_price
                    # 最後一段只由交易後仍持有的股數承擔。
                    contribution_value += held * (current_price - ref_price)
                    basis = "intraday_trade_segments"
        else:
            basis_available = False
            basis = "current_fallback"

        contribution_pct = (contribution_value / opening_total_value * 100
                            if contribution_value is not None and opening_total_value > 0
                            else None)
        current_weight = (
            float(q.get("close")) * current / opening_total_value * 100
            if current_price is not None and opening_total_value > 0 else
            float(holding.get("weight") or 0) if holding else 0.0)
        daily_weight = (
            opening_values.get(code, 0.0) / opening_total_value * 100
            if opening_total_value > 0 else float(holding.get("weight") or 0) if holding else 0.0)

        if holding is None:
            holding = {
                "code": code,
                "name": stock_display_name(code, inst_data, q.get("name")),
                "weight": 0.0, "shares": current, "price": q,
            }

        reduced_today = any(int(x.get("shares_delta") or 0) < 0 for x in logs)
        fully_reduced_today = reduced_today and current == 0
        item = {
            "code": code, "holding": holding,
            "name": holding.get("name") or stock_display_name(code, inst_data, q.get("name")),
            "pct": pct_num,
            "daily_weight": daily_weight,
            "current_weight": current_weight,
            "daily_opening_shares": opening,
            "current_shares": current,
            "reduced_today": reduced_today,
            "fully_reduced_today": fully_reduced_today,
            "basis": basis,
            "basis_available": basis_available,
            "contribution_pct": contribution_pct,
            "day_pl": contribution_value,
            "opening_total_value": opening_total_value,
        }
        rows.append(item)
    return rows


def day_pl_by_code(positions, quotes, today_logs):
    """今日損益金額，今日頁、持股頁、LINE 共用同一個算法。

    今天買的股數從成交價算起，今天賣掉的算到成交價為止。
    回傳 ({代號: 金額}, 合計, 日初市值)；今天全部賣掉的代號也算在合計裡。
    """
    holdings = [{"code": str(p.get("code") or "").strip(), "name": str(p.get("code")), "shares": int(p.get("shares") or 0),
                 "price": (quotes or {}).get(str(p.get("code") or "").strip())}
                for p in positions]
    # 報價還停在前一個交易日（開盤前、休市）時，今天記的買賣先不切。
    today = taiwan_today().strftime("%Y%m%d")
    def live(code):
        day = str(((quotes or {}).get(code) or {}).get("close_date") or "").replace("-", "")[:8]
        return not day or day == today
    today_logs = [log for log in today_logs or [] if live(str(log.get("code") or "").strip())]
    rows = _build_daily_pretrade_exposure(holdings, quotes, today_logs)
    by_code = {r["code"]: r["day_pl"] for r in rows if r["day_pl"] is not None}
    base = rows[0]["opening_total_value"] if rows else 0.0
    return by_code, sum(by_code.values()), base


def _today_realized_by_code(realized_trades, today=None):
    """僅彙總正式 realized_trades 的當日賣出損益；手動刪除持股絕不視為已實現。"""
    target_day = today or taiwan_today()
    result = {}
    for trade in realized_trades or []:
        code = str(trade.get("code") or "").strip()
        sold_on = _position_change_date(trade.get("sold_on"))
        value = trade.get("realized_pl")
        if not code or sold_on != target_day or value is None:
            continue
        try:
            result[code] = result.get(code, 0.0) + float(value)
        except (TypeError, ValueError):
            continue
    return result

_HOME_INTRADAY_STICKY_CACHE = {}

_HOME_INTRADAY_STICKY_LOCK = threading.Lock()

_HOME_INTRADAY_STICKY_TTL = 300

# 首頁允許沿用「同一台灣交易日」最近一次成功取得的行情最多 5 分鐘，
# 讓首輪載入不必先顯示缺漏再跳出結果；_mis_quote_is_current_for_contribution
# 仍會檢查 close_date、時間戳與盤中區間，絕不跨日使用舊資料。
_HOME_QUOTE_FEED_MAX_AGE_SECONDS = 300

_HOME_INTRADAY_DIAG_LOCK = threading.Lock()

_HOME_INTRADAY_DIAG_LAST_AT = 0.0

_HOME_MIS_SINGLE_RETRY_LOCK = threading.Lock()

_HOME_MIS_SINGLE_RETRY_LAST = {}

_HOME_MIS_SINGLE_RETRY_GAP_SECONDS = 15.0

# The intraday API must never hold an iPhone page open while MIS retries time out.
# Keep the latest completed same-day portfolio calculation and refresh it in one background
# job per user. Same-day quote snapshots may be reused; cross-day data is always discarded.
_HOME_INTRADAY_PAYLOAD_CACHE = {}

_HOME_INTRADAY_INVALIDATED_AT = {}

_HOME_INTRADAY_PAYLOAD_CACHE_LOCK = threading.Lock()

_HOME_INTRADAY_REFRESH_LOCK = threading.Lock()

_HOME_INTRADAY_REFRESH_RUNNING = set()

_HOME_INTRADAY_REFRESH_LAST_START = {}

_HOME_INTRADAY_REFRESH_MIN_GAP = 5.0

_HOME_INTRADAY_REFRESH_FAILURES = {}

_HOME_INTRADAY_REFRESH_RETRY_AFTER = {}

_HOME_INTRADAY_REFRESH_BACKOFF_MIN = 15.0

_HOME_INTRADAY_REFRESH_BACKOFF_MAX = 120.0

_HOME_INTRADAY_PAYLOAD_SNAPSHOT_PREFIX = "homepage_intraday_payload:"

_HOME_INTRADAY_PAYLOAD_SNAPSHOT_SAVE_LOCK = threading.Lock()

_HOME_INTRADAY_PAYLOAD_SNAPSHOT_SAVE_LAST = {}


def _home_intraday_payload_snapshot_key(uid):
    return _HOME_INTRADAY_PAYLOAD_SNAPSHOT_PREFIX + str(uid).strip()


def _save_home_intraday_payload_snapshot(uid, payload):
    """Persist a completed same-day calculation so a Render restart can serve it immediately."""
    uid_key = str(uid).strip()
    if not uid_key or not isinstance(payload, dict):
        return False
    portfolio = payload.get("portfolio") or {}
    if not portfolio.get("ready"):
        return False
    day = taiwan_today().isoformat()
    now = time.time()
    with _HOME_INTRADAY_PAYLOAD_SNAPSHOT_SAVE_LOCK:
        if now - float(_HOME_INTRADAY_PAYLOAD_SNAPSHOT_SAVE_LAST.get(uid_key) or 0) < 20:
            return False
        _HOME_INTRADAY_PAYLOAD_SNAPSHOT_SAVE_LAST[uid_key] = now

    snapshot_payload = {"day": day, "saved_at": now, "data": payload}
    def writer():
        try:
            _save_shared_data_snapshot(
                _home_intraday_payload_snapshot_key(uid_key), snapshot_payload,
                data_date=taiwan_today(),
                source_meta={"source": "homepage_intraday_completed_payload", "day": day},
            )
        except Exception as exc:
            print("⚠️ 保存首頁今日績效快照失敗 uid=%s error=%s" % (
                uid_key, type(exc).__name__), flush=True)
    try:
        threading.Thread(target=writer, name="home-intraday-payload-save", daemon=True).start()
        return True
    except Exception:
        return False


def _restore_home_intraday_payload_snapshot(uid, intraday_now, post_close_now):
    """Load only today's completed calculation and never mix intraday with final-close data."""
    try:
        # 首頁只允許沿用最近 5 分鐘內的完整快照；同一天但過舊的資料也不能冒充盤中狀態。
        saved = _load_shared_data_snapshot(
            _home_intraday_payload_snapshot_key(uid), max_age_seconds=300)
        today = taiwan_today().isoformat()
        if not saved or str(saved.get("data_date") or "")[:10] != today:
            return None
        wrapper = saved.get("payload") or {}
        if not isinstance(wrapper, dict) or str(wrapper.get("day") or "") != today:
            return None
        try:
            snapshot_age = time.time() - float(wrapper.get("saved_at") or 0)
        except (TypeError, ValueError, OverflowError):
            return None
        if snapshot_age < -5 or snapshot_age > 300:
            return None
        if float(wrapper.get("saved_at") or 0) <= _HOME_INTRADAY_INVALIDATED_AT.get(str(uid).strip(), 0):
            return None
        data = wrapper.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("portfolio"), dict):
            return None
        if not data["portfolio"].get("ready"):
            return None
        # After 13:30, only a completed official-close payload is safe to restore.
        if post_close_now and bool(data.get("market_open")):
            return None
        if intraday_now and not bool(data.get("market_open")):
            return None
        restored = dict(data)
        restored["portfolio"] = dict(data.get("portfolio") or {})
        restored["market"] = dict(data.get("market") or {}) if data.get("market") else None
        restored["quotes"] = dict(data.get("quotes") or {})
        restored["portfolio"]["same_day_cache"] = True
        restored["portfolio"]["cache_age_seconds"] = max(
            0, int(time.time() - float(wrapper.get("saved_at") or 0)))
        restored["note"] = "先顯示今天最近一次完整計算結果，背景正在驗證最新官方行情；資料更新後會自動刷新。"
        return restored
    except Exception as exc:
        print("⚠️ 還原首頁今日績效快照失敗 uid=%s error=%s" % (
            str(uid).strip(), type(exc).__name__), flush=True)
        return None


def _is_completed_home_close_payload(payload, day=None):
    """True only for a complete same-day payload made from verified final closes."""
    if not isinstance(payload, dict) or payload.get("market_open"):
        return False
    day_key = str(day or taiwan_today().isoformat()).replace("-", "")[:8]
    market = payload.get("market") or {}
    portfolio = payload.get("portfolio") or {}
    if ("正式收盤" not in str(market.get("source") or "") or
            str(market.get("date") or "").replace("-", "")[:8] != day_key or
            not portfolio.get("ready") or int(portfolio.get("stale_count") or 0) > 0):
        return False
    quotes = payload.get("quotes") or {}
    return bool(quotes) and all(
        isinstance(quote, dict) and
        str(quote.get("close_date") or "").replace("-", "")[:8] == day_key and
        bool(quote.get("close_is_final"))
        for quote in quotes.values()
    )


def _usable_saved_home_final_quotes(quotes, codes, now=None, require_all=True):
    """Return validated same-day official closes; optionally require every held symbol."""
    current = now or taiwan_now()
    if not _taiwan_post_close(current) or not isinstance(quotes, dict):
        return None
    result = {}
    for code in dict.fromkeys(str(value).strip() for value in (codes or []) if str(value).strip()):
        quote = quotes.get(code)
        if (not isinstance(quote, dict) or
                not _mis_quote_is_current_for_contribution(quote, now=current) or
                not quote.get("close_is_final")):
            if require_all:
                return None
            continue
        result[code] = dict(quote)
    if require_all and len(result) != len(dict.fromkeys(
            str(value).strip() for value in (codes or []) if str(value).strip())):
        return None
    return result or None


def _sticky_home_quotes(uid, fresh_quotes):
    """Merge official MIS quotes, retaining the last good quote only within the same Taiwan day."""
    now = time.time()
    uid_key = str(uid)
    today_key = taiwan_today().isoformat()
    with _HOME_INTRADAY_STICKY_LOCK:
        state = _HOME_INTRADAY_STICKY_CACHE.get(uid_key)
        # Never migrate an un-dated or previous-day in-memory quote into today's contribution.
        if not isinstance(state, dict) or state.get("day") != today_key:
            state = {"day": today_key, "at": now, "quotes": {}}
            _HOME_INTRADAY_STICKY_CACHE[uid_key] = state
        state.setdefault("day", today_key)
        quotes = state.setdefault("quotes", {})
        for code, quote in (fresh_quotes or {}).items():
            if not isinstance(quote, dict):
                continue
            try:
                price = float(quote.get("close"))
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue
            old = quotes.get(str(code))
            # A freshly downloaded delayed Yahoo bar cannot overwrite a newer official trade.
            if prefer_quote(old, quote):
                quotes[str(code)] = dict(quote)
        state["at"] = now
        return {code: dict(q) for code, q in quotes.items()}

_HOME_INTRADAY_SNAPSHOT_RESTORE_LOCK = threading.Lock()

_HOME_INTRADAY_SNAPSHOT_RESTORED_DAYS = set()

_HOME_INTRADAY_SNAPSHOT_SAVE_LOCK = threading.Lock()

_HOME_INTRADAY_SNAPSHOT_SAVE_LAST = {}


def _home_intraday_quote_snapshot_key(uid):
    return "homepage_intraday_quotes:" + str(uid).strip()


def _restore_home_intraday_quotes(uid):
    """Restore only valid official quotes saved during THIS Taiwan trading day."""
    uid_key = str(uid).strip()
    day = taiwan_today().isoformat()
    restore_key = (uid_key, day)
    with _HOME_INTRADAY_SNAPSHOT_RESTORE_LOCK:
        if restore_key in _HOME_INTRADAY_SNAPSHOT_RESTORED_DAYS:
            return _sticky_home_quotes(uid_key, {})
        _HOME_INTRADAY_SNAPSHOT_RESTORED_DAYS.add(restore_key)
    try:
        saved = _load_shared_data_snapshot(_home_intraday_quote_snapshot_key(uid_key),
                                           max_age_seconds=24 * 3600)
        if not saved or str(saved.get("data_date") or "")[:10] != day:
            return _sticky_home_quotes(uid_key, {})
        payload = saved.get("payload") or {}
        if not isinstance(payload, dict) or str(payload.get("day") or "") != day:
            return _sticky_home_quotes(uid_key, {})
        restored = {}
        for code, quote in (payload.get("quotes") or {}).items():
            if not isinstance(quote, dict):
                continue
            if _mis_quote_is_current_for_contribution(quote):
                restored[str(code)] = dict(quote)
        if restored:
            print("⚡ 還原今日最後有效行情快照 uid=%s quotes=%s" % (uid_key, len(restored)), flush=True)
        return _sticky_home_quotes(uid_key, restored)
    except Exception as exc:
        print("⚠️ 還原今日行情快照失敗：%s" % type(exc).__name__, flush=True)
        return _sticky_home_quotes(uid_key, {})


def _schedule_save_home_intraday_quotes(uid, quotes):
    """Persist today's quote continuity in the background, throttled per user."""
    uid_key = str(uid).strip()
    day = taiwan_today().isoformat()
    clean = {}
    for code, quote in (quotes or {}).items():
        if not isinstance(quote, dict) or not _mis_quote_is_current_for_contribution(quote):
            continue
        try:
            close = float(quote.get("close"))
            previous = float(quote.get("previous_close"))
            pct = float(quote.get("pct"))
        except (TypeError, ValueError):
            continue
        if close <= 0 or previous <= 0:
            continue
        clean[str(code)] = {
            "close": close, "previous_close": previous, "pct": pct,
            "updated_at": str(quote.get("updated_at") or ""),
            "fetched_at": str(quote.get("fetched_at") or ""),
            "quote_updated_at": str(quote.get("quote_updated_at") or ""),
            "trade_at": str(quote.get("trade_at") or ""),
            "source": str(quote.get("source") or "TWSE MIS"),
            "close_date": str(quote.get("close_date") or "").replace("-", "")[:8],
            "close_time": str(quote.get("close_time") or ""),
            "has_live_trade_price": bool(quote.get("has_live_trade_price", True)),
            "close_is_final": bool(quote.get("close_is_final", False)),
        }
    if not clean:
        return False
    now = time.time()
    has_final_close = any(bool(quote.get("close_is_final")) for quote in clean.values())
    with _HOME_INTRADAY_SNAPSHOT_SAVE_LOCK:
        if (not has_final_close and
                now - float(_HOME_INTRADAY_SNAPSHOT_SAVE_LAST.get(uid_key) or 0) < 30):
            return False
        _HOME_INTRADAY_SNAPSHOT_SAVE_LAST[uid_key] = now

    def writer():
        try:
            _save_shared_data_snapshot(
                _home_intraday_quote_snapshot_key(uid_key),
                {"day": day, "quotes": clean, "saved_at": time.time()},
                data_date=taiwan_today(),
                source_meta={"source": "TWSE MIS same-day last-good quotes", "day": day},
            )
        except Exception as exc:
            print("⚠️ 保存今日行情延續快照失敗：%s" % type(exc).__name__, flush=True)
    try:
        threading.Thread(target=writer, name="home-today-quote-snapshot", daemon=True).start()
        return True
    except Exception:
        return False


def _calculate_home_quote_payload(uid, positions, price_map, fresh_contribution_quotes,
                                  market_payload, intraday, today_logs, reduced_codes,
                                  backup_quote_count=0, quote_is_current=None):
    """Shared existing contribution calculation for server and private browser feeds."""
    codes = [str(p.get("code") or "").strip() for p in positions if p.get("code")]
    market_pct = (market_payload or {}).get("pct")
    quote_is_current = quote_is_current or _mis_quote_is_current_for_contribution
    total_value = sum(
        float((price_map.get(str(position.get("code") or "").strip()) or {}).get("close") or 0) *
        int(position.get("shares") or 0)
        for position in positions)
    # 每檔持股獨立維持最後一筆有效報價：本輪有新 MIS 報價就更新，
    # 沒回來的就沿用同日上一筆。不能因為單一檔缺資料，就把整個組合暫停。
    holdings = []
    stale_codes = []
    for position in positions:
        code = str(position.get("code") or "").strip()
        if not code:
            continue
        quote_data = price_map.get(code)
        if not isinstance(quote_data, dict):
            stale_codes.append(code)
            continue
        try:
            close = float(quote_data.get("close"))
        except (TypeError, ValueError):
            stale_codes.append(code)
            continue
        if close <= 0:
            stale_codes.append(code)
            continue
        shares = int(position.get("shares") or 0)
        holdings.append({
            "code": code,
            "name": stock_display_name(code, {}, quote_data.get("name")),
            "shares": shares,
            "weight": (close * shares / total_value * 100) if total_value > 0 else 0.0,
            "price": quote_data,
        })
    # Use the latest eligible official value when computing each valid row. The denominator
    # still includes the full portfolio via its paired previous-close prices, while symbols
    # without a sufficiently recent official tick will be omitted from the contribution list.
    exposure_price_map = dict(price_map)
    exposure_price_map.update(fresh_contribution_quotes)
    exposure_holdings = []
    for holding in holdings:
        row_holding = dict(holding)
        row_code = str(row_holding.get("code") or "").strip()
        row_holding["price"] = exposure_price_map.get(row_code) or row_holding.get("price")
        exposure_holdings.append(row_holding)
    exposure_rows = _build_daily_pretrade_exposure(
        exposure_holdings, exposure_price_map, today_logs)
    base_value = float((exposure_rows[0].get("opening_total_value") if exposure_rows else 0) or 0)
    realized_by_code = (_today_realized_by_code(get_realized_trades(uid, 100))
                        if reduced_codes else {})

    def exposure_label(row):
        current_weight = float(row.get("current_weight") or 0)
        if not row.get("reduced_today"):
            return f"佔你的組合 {float(row.get('daily_weight') or 0):.1f}%"
        current_text = ("目前已刪除（0.0%）" if row.get("fully_reduced_today")
                        else f"目前權重 {current_weight:.1f}%")
        if row.get("basis") == "intraday_trade_segments":
            return f"今日交易切段：操作前 {float(row.get('daily_weight') or 0):.1f}%／{current_text}"
        if row.get("basis") == "current":
            return f"今日基準：操作前 {float(row.get('daily_weight') or 0):.1f}%／{current_text}"
        return f"今日基準資料不足，暫用目前權重 {current_weight:.1f}%"

    contribution_rows = []
    for row in exposure_rows:
        code = str(row.get("code") or "").strip()
        # Do not let a quote retained only in the same-day sticky cache appear in today's
        # winner/loser list. No sufficiently fresh official quote means no contribution row.
        quote_data = fresh_contribution_quotes.get(code)
        if not quote_data:
            continue
        try:
            pct = float(quote_data.get("pct"))
        except (TypeError, ValueError):
            continue
        # V232：若今天有買／賣，必須使用實際交易切段後的
        # contribution_pct；不能再用「目前／操作前權重 × 今日整日漲跌」，
        # 否則賣出後的跌幅仍會被算進已賣部位。
        contribution = row.get("contribution_pct")
        if contribution is None:
            contribution = float(row.get("daily_weight") or 0) * pct / 100
        contribution = float(contribution)
        code = str(row.get("code") or "").strip()
        realized_value = realized_by_code.get(code)
        contribution_rows.append({
            "code": code,
            "name": row.get("name") or code,
            "pct": pct,
            "contribution": contribution,
            "basis_text": exposure_label(row) + "；" + str(quote_data.get("source") or "來源未提供") + "；行情 " + str(quote_data.get("updated_at") or quote_data.get("trade_at") or "時間未提供"),
            "realized_pl": realized_value,
        })
    # A partial sum is not the portfolio's total return. Individual fresh quote rows can
    # still be listed, but the aggregate stays unavailable until every holding is current.
    stale_codes = [code for code in codes if code not in fresh_contribution_quotes]
    stale_names = [stock_display_name(code, {}, None) for code in stale_codes]
    portfolio_pct = (sum(item["contribution"] for item in contribution_rows)
                     if contribution_rows and not stale_codes else None)
    positive = sorted((item for item in contribution_rows if item["contribution"] > 0),
                      key=lambda item: item["contribution"], reverse=True)
    negative = sorted((item for item in contribution_rows if item["contribution"] < 0),
                      key=lambda item: item["contribution"])
    relative = (portfolio_pct - market_pct
                if portfolio_pct is not None and market_pct is not None else None)
    # API 回傳行情也使用本輪已驗證的官方 quote，而非 sticky display cache。
    # 收盤後尤其重要：快取中的同日盤中 quote 可能尚未帶 close_is_final。
    quote_payload = {}
    for _code, _quote in fresh_contribution_quotes.items():
        if _code not in codes or not quote_is_current(_quote):
            continue
        try:
            quote_payload[_code] = {
                "close": float(_quote.get("close")),
                "pct": float(_quote.get("pct")),
                "updated_at": str(_quote.get("updated_at") or _quote.get("trade_at") or ""),
                "fetched_at": str(_quote.get("fetched_at") or ""),
                "close_date": str(_quote.get("close_date") or "").replace("-", "")[:8],
                "close_is_final": bool(_quote.get("close_is_final")),
                "source": str(_quote.get("source") or "TWSE MIS same-day cache"),
            }
        except (TypeError, ValueError):
            continue
    print("📊 首頁今日績效計算：uid=%s，有效行情=%s/%s，貢獻列=%s，缺漏=%s，組合=%s，相對大盤=%s，大盤=%s，盤中=%s" % (
        str(uid).strip(), len(fresh_contribution_quotes), len(codes),
        len(contribution_rows), len(stale_codes),
        ("%.4f%%" % portfolio_pct) if portfolio_pct is not None else "資料不足",
        ("%.4f%%" % relative) if relative is not None else "資料不足",
        ("%.4f%%" % market_pct) if market_pct is not None else "資料不足", intraday), flush=True)
    return {
        # market_open=False 告訴前端更新完這份收盤資料後停止輪詢；payload 本身仍
        # 含今日正式收盤的持股、組合與相對大盤數據，不能在前端提早丟掉。
        "ok": True, "market_open": intraday,
        "fetched_at": taiwan_now().strftime("%Y-%m-%d %H:%M:%S"),
        "market": market_payload,
        "quotes": quote_payload,
        "portfolio": {"pct": portfolio_pct, "relative": relative,
                      "positive": positive, "negative": negative,
                      "base_value": base_value,
                      "day_amounts": {item["code"]: round(item["contribution"] / 100 * base_value)
                                      for item in contribution_rows} if base_value else {},
                      "impact_sums": [sum(item["contribution"] for item in contribution_rows if item["contribution"] > 0),
                                      sum(item["contribution"] for item in contribution_rows if item["contribution"] < 0)],
                      "impact_counts": [sum(item["contribution"] > 0 for item in contribution_rows),
                                        sum(item["contribution"] < 0 for item in contribution_rows)],
                "stale_names": stale_names[:6],
                "stale_count": len(stale_names), "ready": True},
        "note": (("收盤行情尚未補齊；官方資料缺價，尚未取得全部持股的正式收盤價；"
                  if stale_codes and not intraday else
                  "盤中報價尚未補齊；官方資料缺價，延遲備援尚未涵蓋全部持股；"
                  if stale_codes else
                  "首頁今日正式收盤行情已保存；後續重整會沿用已保存資料。"
                  if not intraday else "首頁盤中行情已更新；") +
                 (f"本輪有 {backup_quote_count} 檔使用 Yahoo 1 分 K 備援（可能延遲，非官方即時）；" if backup_quote_count else "") +
                 "若 MIS 本輪漏回個股，會沿用今天先前已成功取得的有效報價；絕不沿用前一交易日行情。"
                 "尚未有今天有效報價的標的暫不計入整體貢獻。"),
    }


def _refresh_home_intraday_payload_sync(uid):
    """同步取得今日完整持股行情；收盤後也會計算正式收盤的今日績效。"""
    now = taiwan_now()
    intraday = _is_taiwan_intraday_window(now)
    post_close = _taiwan_post_close(now)
    if not intraday and not post_close:
        return {"ok": True, "market_open": False, "updates": [],
                "note": "目前非一般盤中或收盤後時段；沒有新的今日行情可同步。"}
    # 盤中取即時指數；13:30 後改取同日官方正式收盤指數。不能因為市場已收盤，
    # 就把尚未更新的盤中頁面留在「今日組合資料不足」。
    if intraday:
        taiex = fetch_taiex_intraday(force_refresh=True, stale_while_revalidate=False)
    else:
        taiex = fetch_taiex_official_close(now=now)
    try:
        market_pct = float(taiex.get("pct")) if taiex and taiex.get("pct") is not None else None
    except (TypeError, ValueError):
        market_pct = None
    market_payload = ({"pct": market_pct, "date": taiex.get("date"), "source": taiex.get("source"),
                       "updated_at": taiex.get("updated_at"),
                       "stale": bool(taiex.get("stale")),
                       "cache_age_seconds": taiex.get("cache_age_seconds")}
                      if market_pct is not None else None)

    positions = merge_positions(get_positions(uid))
    if not positions:
        return {"ok": True, "market_open": intraday, "updates": [],
                "market": market_payload,
                "note": "目前沒有可更新的持股。"}
    codes = [str(position.get("code") or "").strip() for position in positions]
    codes = [code for code in codes if code]
    # Restore this user's last good quotes from today before contacting MIS; this is a
    # background-only database read and can survive a Render process restart.
    restored_quotes = _restore_home_intraday_quotes(uid)
    try:
        # 首頁完整載入允許多等一點，先把全部持股的上市＋上櫃代號一起送入批次。
        # 不依賴可能過期的市場別快取，也不因前一次短輪詢曾重試過而跳過本輪。
        # 底層會將所有代號拆成數個批次並行請求，避免逐檔依序等待。
        # 首頁今日貢獻必須使用「本次官方回應」，不能讓共用快取把同日較早的
        # 盤中 quote 合併回來（收盤後 close_is_final 可能因此仍是 False）。
        # 共用快取只供其他頁面顯示；此處以 cache_result=False 保證貢獻計算用本輪原始回應。
        home_suffix_map = _home_market_suffix_map(codes)
        print("⚡ 首頁行情市場別辨識：已知市場 %s/%s 檔；未辨識才雙市場查詢" % (
            len(home_suffix_map), len(codes)), flush=True)
        saved_final_closes = _usable_saved_home_final_quotes(
            restored_quotes, codes, now=now, require_all=False) or {}
        fresh_price_map = dict(saved_final_closes)
        missing_close_codes = [code for code in codes if code not in saved_final_closes]
        if missing_close_codes:
            fetched_closes = _fetch_twse_mis_quotes(
                missing_close_codes,
                market_suffix={code: home_suffix_map[code] for code in missing_close_codes
                               if code in home_suffix_map},
                force_refresh=True, cache_result=False, quick_mode=True)
            fresh_price_map.update(fetched_closes or {})
        else:
            print("⚡ 首頁沿用今日已保存的正式收盤行情 uid=%s quotes=%s；略過重抓" % (
                str(uid).strip(), len(fresh_price_map)), flush=True)
        fresh_contribution_quotes = {
            str(code): dict(quote) for code, quote in (fresh_price_map or {}).items()
            if _mis_quote_is_current_for_contribution(quote)
        }
        if saved_final_closes and missing_close_codes:
            print("⚡ 首頁沿用已保存的正式收盤行情 %s 檔，只補抓缺漏 %s 檔" % (
                len(saved_final_closes), len(missing_close_codes)), flush=True)
        # One bounded MIS batch is enough per refresh. Missing symbols remain explicitly
        # incomplete; the next background refresh is rate-limited with exponential backoff.
        # Never recursively fan out failed batches from the homepage worker.
        backup_quote_count = 0
        if intraday:
            missing_for_backup = [code for code in codes if code not in fresh_contribution_quotes]
            if missing_for_backup:
                backup_quotes = _fetch_yahoo_intraday_backup_quotes(
                    missing_for_backup, market_suffix=_home_market_suffix_map(missing_for_backup),
                    max_age_minutes=30)
                for code, quote in (backup_quotes or {}).items():
                    if _mis_quote_is_current_for_contribution(quote):
                        fresh_price_map[code] = dict(quote)
                        fresh_contribution_quotes[code] = dict(quote)
                        backup_quote_count += 1
                if backup_quote_count:
                    print("⚠️ 首頁組合以 Yahoo 1 分 K 備援 %s/%s 檔（可能延遲、非官方即時）" % (
                        backup_quote_count, len(missing_for_backup)), flush=True)
        # A successful quote earlier TODAY remains usable when this MIS poll is partial.
        # _sticky_home_quotes date-bounds its state, so this fallback can never cross into yesterday.
        if not intraday and _taiwan_post_close(now):
            missing_for_official_close = [code for code in codes if code not in fresh_contribution_quotes]
            if missing_for_official_close:
                official_closes = _fetch_official_daily_close_quotes(
                    missing_for_official_close,
                    market_suffix={code: home_suffix_map[code] for code in missing_for_official_close
                                   if code in home_suffix_map},
                    now=now)
                for code, quote in (official_closes or {}).items():
                    if _mis_quote_is_current_for_contribution(quote, now=now):
                        fresh_price_map[code] = dict(quote)
                        fresh_contribution_quotes[code] = dict(quote)
                if official_closes:
                    print("⚡ 官方盤後資料補齊持股收盤價 %s/%s 檔；資料已可保存" % (
                        len(fresh_contribution_quotes), len(codes)), flush=True)
        same_day_price_map = _sticky_home_quotes(uid, fresh_price_map)
        same_day_cache_codes = set()
        for _code in codes:
            _cached_quote = same_day_price_map.get(_code)
            _incoming_quote = fresh_contribution_quotes.get(_code)
            if _incoming_quote and prefer_quote(_cached_quote, _incoming_quote):
                continue
            if _incoming_quote and not _mis_quote_is_current_for_contribution(_cached_quote):
                # Retain the newer display price, but don't calculate a fresh return from an
                # older delayed bar or reclassify an expired official observation as current.
                fresh_contribution_quotes.pop(_code, None)
            if _mis_quote_is_current_for_contribution(_cached_quote):
                fresh_contribution_quotes[_code] = dict(_cached_quote)
                fresh_price_map[_code] = dict(_cached_quote)
                same_day_cache_codes.add(_code)

        # Diagnose exactly why positions are missing instead of silently losing ten rows.
        global _HOME_INTRADAY_DIAG_LAST_AT
        if len(fresh_contribution_quotes) < len(codes):
            diag_now = time.time()
            with _HOME_INTRADAY_DIAG_LOCK:
                should_log_diag = diag_now - _HOME_INTRADAY_DIAG_LAST_AT >= 30
                if should_log_diag:
                    _HOME_INTRADAY_DIAG_LAST_AT = diag_now
            if should_log_diag:
                reasons = []
                for missing_code in codes:
                    quote = (fresh_price_map or {}).get(missing_code)
                    if not quote:
                        reason = "MIS未回傳有效成交價"
                    elif not _mis_quote_is_current_for_contribution(quote):
                        stamp = str(quote.get("quote_updated_at") or quote.get("updated_at") or "無更新時間")
                        reason = "資料不新鮮/日期不符:" + stamp
                    else:
                        continue
                    reasons.append(f"{missing_code}({reason})")
                print("⚠️ 今日貢獻行情覆蓋 %s/%s；排除原因：%s" % (
                    len(fresh_contribution_quotes), len(codes), "、".join(reasons[:13])), flush=True)
        # MIS may return a partial set or an older timestamp on adjacent polls. Merge the quotes
        # into a per-user cache for display continuity, but never use that sticky cache itself
        # as proof that the quote is recent enough for today's contribution.
        cache_day = taiwan_today().isoformat()
        with _HOME_INTRADAY_STICKY_LOCK:
            state = _HOME_INTRADAY_STICKY_CACHE.setdefault(
                str(uid), {"day": cache_day, "quotes": {}, "codes": [], "initialized": False}
            )
            if state.get("day") != cache_day:
                state.clear(); state.update({"day": cache_day, "quotes": {}, "codes": [], "initialized": False})
            current_codes = sorted(set(codes))
            if sorted(set(state.get("codes") or [])) != current_codes:
                # 持股組成改變時，保留仍存在的舊報價，但重新要求一次完整首輪快照。
                state["codes"] = current_codes
                state["initialized"] = False
        price_map = _sticky_home_quotes(uid, fresh_price_map)
        _schedule_save_home_intraday_quotes(uid, price_map)
        # Same-day retained quotes are eligible for contribution when the current poll omitted
        # them; a previous trading day's quote never reaches this function's sticky cache.
        for _code in codes:
            if _code not in fresh_contribution_quotes:
                _same_day_quote = price_map.get(_code)
                if (_same_day_quote and
                        str(_same_day_quote.get("close_date") or "").replace("-", "")[:8] == taiwan_today().strftime("%Y%m%d") and
                        _mis_quote_is_current_for_contribution(_same_day_quote)):
                    fresh_contribution_quotes[_code] = dict(_same_day_quote)
        today_logs = get_position_change_logs(uid, 5000, trade_date=taiwan_today())
        reduced_codes = {
            str(log.get("code") or "").strip() for log in today_logs
            if str(log.get("action") or "").strip() == "reduce" and
            int(log.get("shares_delta") or 0) < 0
        }
        missing_reduced = sorted(code for code in reduced_codes if code and code not in price_map)
        if missing_reduced:
            retry_quotes = _fetch_twse_mis_quotes(missing_reduced, force_refresh=False)
            price_map = _sticky_home_quotes(uid, retry_quotes)

        return _calculate_home_quote_payload(
            uid, positions, price_map, fresh_contribution_quotes, market_payload,
            intraday, today_logs, reduced_codes, backup_quote_count)
    except Exception as exc:
        print(f"⚠️ 首頁盤中行情更新失敗（uid={uid}）：{exc}")
        return {"ok": False, "market_open": True, "updates": [], "market": market_payload,
                "note": "首頁盤中行情暫時無法更新；保留頁面最後有效資料。"}


def _invalidate_home_intraday_payload_cache(uid):
    """Drop a user's cached contribution calculation immediately after a holdings mutation."""
    try:
        uid_key = str(uid).strip()
        with _HOME_INTRADAY_PAYLOAD_CACHE_LOCK:
            _HOME_INTRADAY_PAYLOAD_CACHE.pop(uid_key, None)
            # 改持股前存進資料庫的計算結果也不能再拿回來用。
            _HOME_INTRADAY_INVALIDATED_AT[uid_key] = time.time()
        # Keep same-day official quote snapshots: only the share counts/weights changed.
    except Exception:
        pass


def _schedule_home_intraday_payload_refresh(uid):
    """Run slow MIS/DB work off-request-path; only one refresh at a time per user."""
    uid_key = str(uid).strip()
    now_epoch = time.time()
    with _HOME_INTRADAY_REFRESH_LOCK:
        if uid_key in _HOME_INTRADAY_REFRESH_RUNNING:
            return False
        last_start = float(_HOME_INTRADAY_REFRESH_LAST_START.get(uid_key) or 0)
        retry_after = float(_HOME_INTRADAY_REFRESH_RETRY_AFTER.get(uid_key) or 0)
        if (now_epoch - last_start < _HOME_INTRADAY_REFRESH_MIN_GAP or
                now_epoch < retry_after):
            return False
        _HOME_INTRADAY_REFRESH_RUNNING.add(uid_key)
        _HOME_INTRADAY_REFRESH_LAST_START[uid_key] = now_epoch

    def worker():
        started = time.monotonic()
        try:
            payload = _refresh_home_intraday_payload_sync(uid_key)
            portfolio = payload.get("portfolio") or {} if isinstance(payload, dict) else {}
            degraded = bool(isinstance(payload, dict) and
                            ((not payload.get("ok")) or
                             (portfolio and int(portfolio.get("stale_count") or 0) > 0)))
            with _HOME_INTRADAY_REFRESH_LOCK:
                if degraded:
                    failures = min(8, int(_HOME_INTRADAY_REFRESH_FAILURES.get(uid_key) or 0) + 1)
                    _HOME_INTRADAY_REFRESH_FAILURES[uid_key] = failures
                    delay = min(_HOME_INTRADAY_REFRESH_BACKOFF_MAX,
                                _HOME_INTRADAY_REFRESH_BACKOFF_MIN * (2 ** (failures - 1)))
                    _HOME_INTRADAY_REFRESH_RETRY_AFTER[uid_key] = time.time() + delay
                    print("⚠️ 首頁行情不完整，uid=%s 將於 %.0f 秒後再試" % (uid_key, delay), flush=True)
                else:
                    _HOME_INTRADAY_REFRESH_FAILURES.pop(uid_key, None)
                    _HOME_INTRADAY_REFRESH_RETRY_AFTER.pop(uid_key, None)
            if (isinstance(payload, dict) and payload.get("ok") and
                    (payload.get("market_open") or _taiwan_post_close())):
                with _HOME_INTRADAY_PAYLOAD_CACHE_LOCK:
                    _HOME_INTRADAY_PAYLOAD_CACHE[uid_key] = {
                        "day": taiwan_today().isoformat(),
                        "at": time.time(),
                        "data": payload,
                    }
                _save_home_intraday_payload_snapshot(uid_key, payload)
                portfolio = payload.get("portfolio") or {}
                print("⚡ 首頁盤中資料背景刷新完成 uid=%s contribution_rows=%s stale=%s elapsed=%.0fms" % (
                    uid_key, len(portfolio.get("positive") or []) + len(portfolio.get("negative") or []),
                    int(portfolio.get("stale_count") or 0), (time.monotonic()-started)*1000), flush=True)
        except Exception as exc:
            print("⚠️ 首頁盤中資料背景刷新失敗 uid=%s error=%s" % (
                uid_key, type(exc).__name__), flush=True)
            with _HOME_INTRADAY_REFRESH_LOCK:
                failures = min(8, int(_HOME_INTRADAY_REFRESH_FAILURES.get(uid_key) or 0) + 1)
                _HOME_INTRADAY_REFRESH_FAILURES[uid_key] = failures
                delay = min(_HOME_INTRADAY_REFRESH_BACKOFF_MAX,
                            _HOME_INTRADAY_REFRESH_BACKOFF_MIN * (2 ** (failures - 1)))
                _HOME_INTRADAY_REFRESH_RETRY_AFTER[uid_key] = time.time() + delay
        finally:
            with _HOME_INTRADAY_REFRESH_LOCK:
                _HOME_INTRADAY_REFRESH_RUNNING.discard(uid_key)

    try:
        threading.Thread(target=worker, name="home-intraday-refresh", daemon=True).start()
        return True
    except Exception:
        with _HOME_INTRADAY_REFRESH_LOCK:
            _HOME_INTRADAY_REFRESH_RUNNING.discard(uid_key)
        return False


def _build_home_intraday_payload(uid):
    """回傳今日盤中／收盤行情；優先用同日已計算快取，避免首頁首屏重複等候行情。"""
    now = taiwan_now()
    intraday_now = _is_taiwan_intraday_window(now)
    post_close_now = _taiwan_post_close(now)
    if not intraday_now and not post_close_now:
        return {"ok": True, "market_open": False, "updates": [],
                "note": "目前非一般盤中時段；沒有新的今日行情可同步。"}

    # 盤中與收盤後都先查同日計算快取。收盤後的正式收盤結果不會每次開首頁都重抓。
    # 冷啟動或持股行情不完整時，才進入下面的同步／背景刷新路徑。
    intraday = intraday_now
    post_close = post_close_now

    # 冷啟動或持股行情不完整時，不先啟動另一個大盤背景請求，避免跟完整批次搶 MIS。
    # 需要同步刷新時由 _refresh_home_intraday_payload_sync 一次處理大盤與全部持股。
    market_payload = None

    day = taiwan_today().isoformat()
    with _HOME_INTRADAY_PAYLOAD_CACHE_LOCK:
        entry = _HOME_INTRADAY_PAYLOAD_CACHE.get(str(uid).strip())
        cached = (entry.get("data") if isinstance(entry, dict) and entry.get("day") == day else None)
        cache_at = float(entry.get("at") or 0) if isinstance(entry, dict) and entry.get("day") == day else 0
        cached_copy = dict(cached) if isinstance(cached, dict) else None
        if cached_copy is not None:
            cached_copy["portfolio"] = dict(cached_copy.get("portfolio") or {})
            cached_copy["market"] = dict(cached_copy.get("market") or {}) if cached_copy.get("market") else None
            cached_copy["portfolio"]["same_day_cache"] = True
            cached_copy["portfolio"]["cache_age_seconds"] = max(0, int(time.time() - cache_at))
            # Prefer current TAIEX cache if it is available; otherwise retain the most recent
            # same-day index already paired with the portfolio snapshot.
            if market_payload is not None:
                cached_copy["market"] = market_payload
            cached_copy["fetched_at"] = cached_copy.get("fetched_at") or taiwan_now().strftime("%Y-%m-%d %H:%M:%S")

            # V277: after 13:30, never let the last intraday TAIEX cache overwrite
            # the official same-day closing quote. The old path reused a valid-looking
            # intraday payload after close, so the homepage could show a stale/wrong
            # percentage while still labeling it with the 13:30 MIS timestamp.
            if post_close_now:
                _cached_market = cached_copy.get("market") or {}
                _cached_source = str(_cached_market.get("source") or "")
                if "正式收盤" not in _cached_source:
                    # Never make the polling request wait on the official-close network call.
                    _official_close = _fugle_market_quote(now)
                    try:
                        _official_pct = float(_official_close.get("pct")) if (
                            _official_close and _official_close.get("pct") is not None) else None
                    except (TypeError, ValueError):
                        _official_pct = None
                    if _official_pct is not None:
                        market_payload = {
                            "pct": _official_pct,
                            "source": _official_close.get("source") or "TWSE MIS 加權指數正式收盤",
                            "updated_at": _official_close.get("updated_at"),
                            "stale": False,
                            "cache_age_seconds": 0,
                        }
                        cached_copy["market"] = market_payload
                    else:
                        # If official close cannot be verified, don't continue showing
                        # an intraday percentage under a misleading 13:30 timestamp.
                        cached_copy["market"] = None

            age = max(0, int(time.time() - cache_at))
            if age > 0:
                cached_copy["note"] = ("沿用今天最近一次成功行情（約 %s 秒前），背景同步最新報價；"
                                       "若官方本輪漏回，會保留今天已取得的價格，不會改用前一交易日。" % age)

    # 即時卡片不應等待 MIS 網路請求完成：同一天已有計算結果時先立即回傳，
    # 並確實啟動唯一的背景刷新工作。快照不是計算來源；這裡回傳的是現有同日報價
    # 計算結果，背景完成後下一次輪詢就會拿到新價格與重新計算的正負貢獻。
    if cached_copy is not None:
        cached_portfolio = cached_copy.get("portfolio") or {}
        cached_stale = int(cached_portfolio.get("stale_count") or 0)
        age = max(0, int(time.time() - cache_at))
        with _realtime_cache_lock:
            cached_index = (_taiex_intraday_cache.get("data")
                            if _taiex_intraday_cache.get("day") == taiwan_today().isoformat()
                            else None)
            index_at = float(_taiex_intraday_cache.get("at") or 0)
        # Intraday cache is only authoritative during the live session.
        # After close, keep the official closing payload installed above.
        if intraday_now and isinstance(cached_index, dict) and index_at:
            index_age = max(0, int(time.time() - index_at))
            cached_copy["market"] = dict(cached_index)
            if index_age > TAIEX_INTRADAY_MAX_AGE_SECONDS:
                cached_copy["market"]["stale"] = True
                cached_copy["market"]["cache_age_seconds"] = index_age
            else:
                cached_copy["market"].pop("stale", None)
                cached_copy["market"].pop("cache_age_seconds", None)
        # <=2 秒的完整計算不用再觸發網路；其餘情況用背景刷新，不能讓 API 等外部行情。
        _cached_market_after_refresh = cached_copy.get("market") or {}
        _cached_market_is_official_close = "正式收盤" in str(
            _cached_market_after_refresh.get("source") or "")
        if (cached_stale == 0 and cached_portfolio.get("ready") and
                (age <= 2 or (post_close and age <= 300) or
                 (post_close and _is_completed_home_close_payload(cached_copy))) and
                (not post_close or _cached_market_is_official_close)):
            return cached_copy
        refresh_started = _schedule_home_intraday_payload_refresh(uid)
        cached_copy["portfolio"]["refreshing"] = bool(refresh_started or cached_stale > 0 or age > 2)
        cached_copy["note"] = (
            "正在背景同步最新官方行情；目前先顯示今天最近一次有效報價，"
            "更新完成後會重新計算全部持股貢獻與相對大盤。"
            if cached_stale == 0 else
            "今日行情尚有缺漏，正在背景補抓；已取得的同日報價暫時保留，不拿前一交易日資料補值。"
        )
        return cached_copy

    # Cold start / Render restart: first try a persisted completed calculation from TODAY.
    # If there is none, do not block the page on several MIS timeouts; start one background
    # refresh and return a pending payload so the browser can poll for the completed result.
    restored = _restore_home_intraday_payload_snapshot(uid, intraday_now, post_close_now)
    if isinstance(restored, dict):
        if post_close_now:
            _restored_market = restored.get("market") or {}
            if "正式收盤" not in str(_restored_market.get("source") or ""):
                # Render this API immediately; the shared helper fetches close data in background.
                _official_close = _fugle_market_quote(now)
                try:
                    _official_pct = float(_official_close.get("pct")) if (
                        _official_close and _official_close.get("pct") is not None) else None
                except (TypeError, ValueError):
                    _official_pct = None
                if _official_pct is not None:
                    restored["market"] = {
                        "pct": _official_pct,
                        "source": _official_close.get("source") or "TWSE MIS 加權指數正式收盤",
                        "updated_at": _official_close.get("updated_at"),
                        "date": _official_close.get("date"),
                        "stale": False,
                        "cache_age_seconds": 0,
                    }
                else:
                    restored["market"] = None
        with _HOME_INTRADAY_PAYLOAD_CACHE_LOCK:
            _HOME_INTRADAY_PAYLOAD_CACHE[str(uid).strip()] = {
                "day": day, "at": time.time(), "data": restored,
            }
        if not (post_close_now and _is_completed_home_close_payload(restored)):
            _schedule_home_intraday_payload_refresh(uid)
        return restored

    refresh_started = _schedule_home_intraday_payload_refresh(uid)
    market_cached = None
    if intraday_now:
        with _realtime_cache_lock:
            cached_index = (_taiex_intraday_cache.get("data")
                            if _taiex_intraday_cache.get("day") == day else None)
            cached_index_at = float(_taiex_intraday_cache.get("at") or 0)
        if isinstance(cached_index, dict):
            market_cached = dict(cached_index)
            market_cached["stale"] = bool(time.time() - cached_index_at > TAIEX_INTRADAY_MAX_AGE_SECONDS)
            market_cached["cache_age_seconds"] = max(0, int(time.time() - cached_index_at))
    return {
        "ok": True,
        # Keep polling enabled while the first completed calculation is being produced,
        # even if this request happens just after market close.
        "market_open": True,
        "fetched_at": taiwan_now().strftime("%Y-%m-%d %H:%M:%S"),
        "market": market_cached,
        "quotes": {},
        "portfolio": {"pct": None, "relative": None, "positive": [], "negative": [],
                      "stale_names": [], "stale_count": 0, "ready": False,
                      "refreshing": bool(refresh_started)},
        "note": "正在背景取得並驗證今日官方行情；完成後會自動顯示組合與相對大盤，不會用前一交易日數字代替。",
    }


def _home_market_suffix_map(codes):
    """首頁即時行情先用公司基本資料辨識上市／上櫃，只向正確市場請求一次。

    只有市場別未知時才讓 _twse_mis_quote_symbols 同時查 tse／otc 作 fallback；
    不要把每一檔已知市場的持股都變成兩個請求代號。
    """
    try:
        _load_stock_info_file_cache()
    except Exception:
        pass
    market_map = _market_cache.get("map") or {}
    result = {}
    for raw_code in codes or []:
        code = str(raw_code or "").strip()
        if not code:
            continue
        market = str(market_map.get(code) or "").strip().lower()
        if market in ("上市", "twse", "listed", "tw", "tse"):
            result[code] = ".TW"
        elif market in ("上櫃", "上柜", "tpex", "otc", "two"):
            result[code] = ".TWO"
        else:
            known = _suffix_cache.get(code)
            if known in (".TW", ".TWO"):
                result[code] = known
    return result


def _mis_quote_is_current_for_contribution(quote, now=None, max_age_seconds=None):
    """接受官方 MIS 當次回應中的「台灣今日」最後成交價，不拿前一交易日補洞。

    MIS 的 d 是交易日期；t 與 tlong 都對應最近成交時間，並不代表 HTTP 報價快照
    最近多久被伺服器刷新。低周轉股可能在今天早些時候成交，價格仍是 MIS 當下回傳
    的最新已知成交價；因此不能因最後成交超過 120 秒就錯誤排除。是否為今天仍以
    官方日期及同日交易時段驗證。max_age_seconds 保留作向下相容，刻意不再套用。
    收盤後則只接受今日正式收盤報價。
    """
    if not isinstance(quote, dict):
        return False
    current = now or taiwan_now()
    today_key = current.date().strftime("%Y%m%d")
    close_day = str(quote.get("close_date") or "").strip().replace("-", "")[:8]
    if close_day != today_key:
        return False

    if _taiwan_post_close(current):
        return bool(quote.get("close_is_final"))
    if not _is_taiwan_intraday_window(current):
        return False
    if quote.get("has_live_trade_price") is False:
        return False

    # Use the time this server successfully received the official feed as freshness; t/tlong are
    # last-trade times and may remain old for a low-volume stock. Never treat an old persisted
    # quote as live just because its trade date happens to be today.
    fetched_stamp = str(quote.get("fetched_at") or "").strip()
    if not fetched_stamp:
        return False
    try:
        fetched_dt = datetime.fromisoformat(fetched_stamp)
        if fetched_dt.tzinfo is None:
            fetched_dt = fetched_dt.replace(tzinfo=TW_TZ)
        else:
            fetched_dt = fetched_dt.astimezone(TW_TZ)
        feed_age = (current - fetched_dt).total_seconds()
        if feed_age < -5 or feed_age > _HOME_QUOTE_FEED_MAX_AGE_SECONDS:
            return False
    except (TypeError, ValueError, OverflowError):
        return False

    stamp = str(quote.get("quote_updated_at") or quote.get("updated_at") or "").strip()
    if not stamp and quote.get("close_time"):
        stamp = f"{close_day} {quote.get('close_time')}"
    parsed = None
    for fmt in ("%Y%m%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y%m%d %H:%M"):
        try:
            parsed = datetime.strptime(stamp[:19], fmt).replace(tzinfo=TW_TZ)
            break
        except (TypeError, ValueError):
            continue
    # 沿用舊版持股／貢獻取用方式：官方 MIS 明確回報台灣今天的資料，
    # 即使低成交量股票的成交時間較早或 tlong 欄位缺漏，也可以沿用今天最後有效報價。
    # 但絕不跨日：close_date 必須是今天；若時間戳明確落在未來或非盤中，仍拒絕。
    source_text = str(quote.get("source") or "")
    is_yahoo_backup = "Yahoo Finance 1 分 K 備援" in source_text
    if parsed is None:
        return (not is_yahoo_backup and "MIS" in source_text.upper())
    if parsed.strftime("%Y%m%d") != today_key:
        return False
    minute_of_day = parsed.hour * 60 + parsed.minute
    current_minute = current.hour * 60 + current.minute
    if not (8 * 60 + 55 <= minute_of_day <= 13 * 60 + 30 and
            minute_of_day <= current_minute + 1):
        return False
    # Yahoo's TW quotes may be delayed; use them only as explicitly labelled backup and
    # only while the last 1-minute bar is recent enough not to become a stale price.
    if is_yahoo_backup:
        trade_age = (current - parsed).total_seconds()
        if trade_age < -60 or trade_age > 30 * 60:
            return False
    return True

_FUGLE_MARKET_CLOSE_LOCK = threading.Lock()

_FUGLE_MARKET_CLOSE_CACHE = {"day": None, "data": None, "attempt_at": 0, "running": False}


def _fugle_market_quote(now):
    """Index failure cannot delay a portfolio that already has all Fugle stock prices."""
    if _is_taiwan_intraday_window(now):
        return fetch_taiex_intraday(stale_while_revalidate=True)
    if not _taiwan_post_close(now):
        return None
    day = now.date().isoformat()
    with _FUGLE_MARKET_CLOSE_LOCK:
        state = _FUGLE_MARKET_CLOSE_CACHE
        if state["day"] != day:
            state.update(day=day, data=None, attempt_at=0, running=False)
        result = dict(state["data"]) if state["data"] else None
        if state["running"] or time.time()-state["attempt_at"] < 30:
            return result
        state.update(running=True, attempt_at=time.time())
    def refresh():
        try:
            value = fetch_taiex_official_close(now=now)
            with _FUGLE_MARKET_CLOSE_LOCK:
                if state["day"] == day and value:
                    state["data"] = value
        finally:
            with _FUGLE_MARKET_CLOSE_LOCK:
                if state["day"] == day:
                    state["running"] = False
    threading.Thread(target=refresh, name="fugle-market-close", daemon=True).start()
    return result
