"""今日頁與持股頁共用的報價快照。"""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from daily_home_context import _HOMEPAGE_CACHE_LOCK, _HOMEPAGE_SHARED_CACHE, _HOMEPAGE_SHARED_CACHE_BY_KEY
from datetime import date, datetime, timezone
from home_quotes import _home_market_suffix_map, _mis_quote_is_current_for_contribution, _sticky_home_quotes
from market_index import fetch_taiex_summary
from price_history import saved_after_last_close
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import (
    _TWSE_MIS_CACHE, _fetch_twse_mis_quotes, _fetch_yahoo_intraday_backup_quotes,
    _load_stock_info_file_cache, _market_cache, _realtime_cache, _realtime_cache_lock,
    _realtime_cache_period, get_realtime_stocks_bulk,
)
from tw_calendar import _is_taiwan_intraday_window, taiwan_today


_HOMEPAGE_QUOTE_MAP_CACHE = {}

_HOMEPAGE_QUOTE_MAP_LOCK = threading.RLock()

_HOMEPAGE_QUOTE_CACHE_SAVING = set()

_HOMEPAGE_QUOTE_MAP_REFRESH_AFTER = max(900.0, float(os.environ.get("HOMEPAGE_QUOTE_MAP_REFRESH_AFTER_SECONDS", "1800")))

_HOMEPAGE_QUOTE_MAP_MAX_STALE = max(86400.0, float(os.environ.get("HOMEPAGE_QUOTE_MAP_MAX_STALE_SECONDS", "604800")))

_HOMEPAGE_QUOTE_SETTLED = (18, 0)  # 這時收盤日線已定案，之後到開盤前不用重抓

_HOMEPAGE_QUOTE_REFRESH_DELAY = 6.0  # 主機只有 0.15 顆 CPU：先讓畫面出來，再重抓日線

_HOMEPAGE_QUOTE_REFRESH_LOCK = threading.Lock()

_HOMEPAGE_QUOTE_REFRESHING = set()

_HOMEPAGE_QUOTE_REFRESH_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="quote-history-refresh")

_HOMEPAGE_TAIEX_REFRESH_LOCK = threading.Lock()

_HOMEPAGE_TAIEX_REFRESH_RUNNING = False


def _schedule_homepage_taiex_refresh(shared_key):
    """在背景更新大盤摘要，不讓單次指數來源等待拖慢首頁導覽。"""
    global _HOMEPAGE_TAIEX_REFRESH_RUNNING
    with _HOMEPAGE_TAIEX_REFRESH_LOCK:
        if _HOMEPAGE_TAIEX_REFRESH_RUNNING:
            return False
        _HOMEPAGE_TAIEX_REFRESH_RUNNING = True

    def worker():
        global _HOMEPAGE_TAIEX_REFRESH_RUNNING
        try:
            fresh = fetch_taiex_summary()
            with _HOMEPAGE_CACHE_LOCK:
                _entry = _HOMEPAGE_SHARED_CACHE_BY_KEY.get(shared_key)
                current = (_entry.get("value") if _entry else
                           (_HOMEPAGE_SHARED_CACHE.get("value") if _HOMEPAGE_SHARED_CACHE.get("key") == shared_key else None))
                if isinstance(current, (list, tuple)) and len(current) >= 6:
                    updated = list(current)
                    updated[5] = fresh if isinstance(fresh, dict) and fresh else None
                    if _entry is not None:
                        _entry.update({"ts": time.monotonic(), "value": updated})
                    if _HOMEPAGE_SHARED_CACHE.get("key") == shared_key:
                        _HOMEPAGE_SHARED_CACHE.update({"ts": time.monotonic(), "value": updated})
            print("⏱️ 今日大盤摘要背景更新完成", flush=True)
        except Exception as exc:
            print("⚠️ 大盤摘要背景更新失敗：%s" % exc, flush=True)
        finally:
            with _HOMEPAGE_TAIEX_REFRESH_LOCK:
                _HOMEPAGE_TAIEX_REFRESH_RUNNING = False

    threading.Thread(target=worker, name="homepage-taiex-refresh", daemon=True).start()
    return True

# 首頁佳句只使用本機固定文字；依台灣日期選擇，同一天重整仍維持同一句。
# 分成四組輪替，讓風險、進退、市場觀察與心態提醒依序出現。
HOMEPAGE_QUOTE_GROUPS = {
    "風險控管": (
        "未雨綢繆，防患未然。",
        "居安思危，未雨綢繆。",
        "防微杜漸，慎終如始。",
        "謹小慎微，安不忘危。",
        "如履薄冰，如臨深淵。",
        "三思而後行，謀定而後動。",
        "量力而為，適可而止。",
        "知止不殆，知足不辱。",
        "穩紮穩打，步步為營。",
        "小心駛得萬年船。",
        "留有餘地，方能轉圜。",
        "先求不敗，再圖勝局。",
        "審慎而行，穩中求進。",
        "防患未萌，未雨先備。",
        "安不忘危，治不忘亂。",
        "履霜知冰，見微知著。",
        "慎始慎終，行穩致遠。",
        "欲思其利，必慮其害。",
        "明者防禍於未萌，智者圖患於未然。",
        "輕諾必寡信，躁進易失守。",
    ),
    "進退紀律": (
        "知進知退，方能久勝。",
        "見好就收，落袋為安。",
        "當斷則斷，不斷則亂。",
        "能屈能伸，方成大器。",
        "急流勇退，明哲保身。",
        "去留有度，取捨有方。",
        "欲速不達，戒急用忍。",
        "進可攻，退可守。",
        "得意不忘形，失意不失志。",
        "取捨之間，見其格局。",
        "退一步海闊天空。",
        "事緩則圓，心定則明。",
        "勝不驕，敗不餒。",
        "寵辱不驚，去留無意。",
        "靜觀其變，伺機而動。",
        "能進能退，方可長久。",
        "過猶不及，適可而止。",
        "不疾不徐，從容應對。",
        "欲進先退，欲取先予。",
        "藏器於身，待時而動。",
    ),
    "市場觀察": (
        "審時度勢，順勢而為。",
        "因時制宜，因勢利導。",
        "見微知著，洞燭機先。",
        "風起於青萍之末。",
        "山雨欲來風滿樓。",
        "盛極必衰，物極必反。",
        "否極泰來，泰極否來。",
        "潮起潮落，盈虧有時。",
        "人無千日好，花無百日紅。",
        "水到渠成，瓜熟蒂落。",
        "螳螂捕蟬，黃雀在後。",
        "兼聽則明，偏信則暗。",
        "以靜制動，後發先至。",
        "先見之明，未雨之備。",
        "運籌帷幄，決勝千里。",
        "察勢而動，順勢而行。",
        "日中則昃，月滿則虧。",
        "長江後浪推前浪。",
        "海納百川，有容乃大。",
        "逆水行舟，不進則退。",
    ),
    "投資心態": (
        "戒貪戒躁，量力而為。",
        "淡泊明志，寧靜致遠。",
        "不以物喜，不以己悲。",
        "心平氣和，從容應對。",
        "厚積薄發，水到渠成。",
        "守拙藏鋒，韜光養晦。",
        "積小勝為大勝。",
        "一鼓作氣，再而衰，三而竭。",
        "失之東隅，收之桑榆。",
        "塞翁失馬，焉知非福。",
        "勝固欣然，敗亦可喜。",
        "吃得苦中苦，方為人上人。",
        "行穩致遠，久久為功。",
        "千里之行，始於足下。",
        "不忘初心，方得始終。",
        "精誠所至，金石為開。",
        "功不唐捐，玉汝於成。",
        "守正出奇，厚德載物。",
        "慢工出細活，磨刀不誤砍柴工。",
        "靜水流深，大智若愚。",
    ),
}


def _homepage_quote_for(display_date=None):
    """依台灣日期固定選句；不使用 random、不查資料，也不產生外部請求。"""
    groups = tuple(HOMEPAGE_QUOTE_GROUPS.values())
    if not groups:
        return "知進知退，方能久勝。"
    try:
        day = display_date if isinstance(display_date, date) else taiwan_today()
        ordinal = day.toordinal()
    except (AttributeError, TypeError, ValueError):
        ordinal = taiwan_today().toordinal()
    group = groups[ordinal % len(groups)]
    return group[(ordinal // len(groups)) % len(group)]


def _homepage_quote_snapshot_key(uid):
    # 個人持股頁只快取行情技術序列，不保存股數、成本或其他持倉明細。
    return "homepage_quote_map:%s" % str(uid)


def _homepage_quote_map_restore(payload, codes):
    """從持久快照還原 3mo 價格序列，讓冷啟動不必同步重抓十幾檔 Yahoo 日線。"""
    if not isinstance(payload, dict):
        return None
    expected = tuple(sorted(set(str(c).strip() for c in codes if c)))
    saved = tuple(sorted(set(str(c).strip() for c in (payload.get("codes") or []) if c)))
    if not expected or not saved:
        return None
    prices = payload.get("prices")
    if not isinstance(prices, dict):
        return None
    # V256: after a user adds/removes one holding, reuse the saved 3-month series for
    # the overlapping codes instead of treating the entire user's quote cache as invalid.
    overlap = [code for code in expected if code in saved and code in prices]
    if not overlap:
        return None
    restored = {}
    for code in overlap:
        item = prices.get(code)
        if not isinstance(item, dict) or not item.get("close"):
            continue
        q = dict(item)
        # JSONB 會把 datetime.date 寫成 ISO 字串；圖表／相關係數邏輯使用 date 物件。
        fixed_dates = []
        for value in q.get("close_dates") or []:
            if isinstance(value, date):
                fixed_dates.append(value)
                continue
            try:
                fixed_dates.append(datetime.fromisoformat(str(value)[:10]).date())
            except (TypeError, ValueError):
                continue
        if fixed_dates:
            q["close_dates"] = fixed_dates
        for list_key in ("closes", "highs", "lows", "volumes", "adj_closes"):
            raw_list = q.get(list_key)
            if isinstance(raw_list, list):
                cleaned = []
                for value in raw_list:
                    try:
                        cleaned.append(float(value) if value is not None else None)
                    except (TypeError, ValueError):
                        cleaned.append(None)
                q[list_key] = cleaned
        restored[code] = q
    return restored or None


def _save_homepage_quote_map_async(uid, codes, prices):
    """背景保存行情序列，避免把 JSONB 寫入延遲加到當前頁面的回應時間。"""
    key = _homepage_quote_snapshot_key(uid)
    signature = tuple(sorted(set(str(c).strip() for c in codes if c)))
    if not prices or not signature or not all(code in prices for code in signature):
        return
    with _HOMEPAGE_QUOTE_MAP_LOCK:
        if key in _HOMEPAGE_QUOTE_CACHE_SAVING:
            return
        _HOMEPAGE_QUOTE_CACHE_SAVING.add(key)
    def writer():
        try:
            payload = {
                "codes": list(signature),
                "prices": {code: {k: v for k, v in dict(prices[code]).items()
                                  if k not in {"_history_cache_stale", "_history_cache_age_seconds"}}
                           for code in signature},
                "cache_period": "%s:%s" % _realtime_cache_period(),
                "saved_at": time.time(),
            }
            _save_shared_data_snapshot(
                key, payload, data_date=taiwan_today(),
                source_meta={"source": "homepage_quote_map", "range": "3mo", "captured_on": taiwan_today().isoformat()},
            )
            print("⚡ 首頁行情序列已背景保存（%s 檔）" % len(signature), flush=True)
        except Exception as exc:
            print("⚠️ 首頁行情序列背景保存失敗：%s" % type(exc).__name__, flush=True)
        finally:
            with _HOMEPAGE_QUOTE_MAP_LOCK:
                _HOMEPAGE_QUOTE_CACHE_SAVING.discard(key)
    threading.Thread(target=writer, name="home-quote-cache-save", daemon=True).start()


def _homepage_merge_official_quotes(prices, codes, market_suffix=None, force_refresh=False, user_id=None, allow_network=True):
    """將官方 MIS 當下價格疊到已快取的歷史序列，不為更新現價重抓整段 Yahoo 日線。"""
    result = {str(code): dict(item) for code, item in (prices or {}).items()
              if isinstance(item, dict)}
    codes = list(dict.fromkeys(str(c).strip() for c in (codes or []) if c))
    if not codes:
        return result
    if allow_network:
        try:
            # 先使用 stock_info 的真實市場別，只送對應的 tse／otc 代號；未知市場才雙查。
            # 13 檔持股因此通常是 13 個代號，而不是 26 個，再由底層並行拆批。
            effective_market_suffix = (market_suffix if market_suffix is not None
                                       else _home_market_suffix_map(codes))
            quotes = _fetch_twse_mis_quotes(
                codes, market_suffix=effective_market_suffix, force_refresh=force_refresh)
            if force_refresh:
                valid_codes = {code for code, quote in (quotes or {}).items()
                               if _mis_quote_is_current_for_contribution(quote)}
                missing_codes = [code for code in codes if code not in valid_codes]
                # 首頁允許多等一輪：把第一輪漏掉的代號再整批抓一次，不逐檔打網路。
                if missing_codes:
                    time.sleep(0.35)
                    retry_suffixes = (_home_market_suffix_map(missing_codes)
                                      if market_suffix is None else market_suffix)
                    retry_quotes = _fetch_twse_mis_quotes(
                        missing_codes, market_suffix=retry_suffixes, force_refresh=True,
                        cache_result=False, quick_mode=False)
                    for code, quote in (retry_quotes or {}).items():
                        if _mis_quote_is_current_for_contribution(quote):
                            quotes[code] = quote
                valid_codes = {code for code, quote in (quotes or {}).items()
                               if _mis_quote_is_current_for_contribution(quote)}
                backup_missing = [code for code in codes if code not in valid_codes]
                if backup_missing and _is_taiwan_intraday_window():
                    backup_quotes = _fetch_yahoo_intraday_backup_quotes(
                        backup_missing, market_suffix=effective_market_suffix, max_age_minutes=30)
                    for code, quote in (backup_quotes or {}).items():
                        if _mis_quote_is_current_for_contribution(quote):
                            quotes[code] = dict(quote)
                    valid_codes = {code for code, quote in (quotes or {}).items()
                                   if _mis_quote_is_current_for_contribution(quote)}
                    if backup_quotes:
                        print("⚠️ 首頁歷史序列已用標示的 Yahoo 1 分 K 備援；可能延遲，非官方即時", flush=True)
                print("📈 首頁完整行情批次：有效 %s/%s 檔；本輪補抓 %s 檔" % (
                    len(valid_codes), len(codes), len(missing_codes)), flush=True)
                quotes = {code: quote for code, quote in (quotes or {}).items()
                          if _mis_quote_is_current_for_contribution(quote)}
        except Exception as exc:
            print("⚠️ 快取行情的 MIS 疊加失敗，先沿用最近有效行情：%s" % type(exc).__name__, flush=True)
            quotes = {}
    else:
        # A page render must not block on upstream MIS retries. Use only today's known official
        # quotes; the dedicated live API refreshes them in the background.
        quotes = {}
        if user_id is not None:
            quotes.update(_sticky_home_quotes(user_id, {}))
        today_key = taiwan_today().strftime("%Y%m%d")
        with _realtime_cache_lock:
            if _TWSE_MIS_CACHE.get("day") == taiwan_today().isoformat():
                for code, quote in (_TWSE_MIS_CACHE.get("data") or {}).items():
                    if (code in codes and isinstance(quote, dict) and
                            str(quote.get("close_date") or "").replace("-", "")[:8] == today_key):
                        quotes.setdefault(code, dict(quote))
        quotes = {code: quote for code, quote in quotes.items()
                  if _mis_quote_is_current_for_contribution(quote)}
    today = taiwan_today()
    if user_id is not None:
        try:
            today_quotes = {str(code): dict(quote) for code, quote in (quotes or {}).items()
                            if _mis_quote_is_current_for_contribution(quote)}
            if today_quotes:
                _sticky_home_quotes(user_id, today_quotes)
        except Exception as cache_exc:
            print("⚠️ 首頁同日行情快照預熱失敗：%s" % type(cache_exc).__name__, flush=True)
    for code, quote in (quotes or {}).items():
        if not isinstance(quote, dict):
            continue
        try:
            close = float(quote.get("close") or 0)
            pct = float(quote.get("pct"))
        except (TypeError, ValueError):
            continue
        if close <= 0:
            continue
        item = dict(result.get(code) or {})
        item.update({
            "code": code,
            "close": close,
            "pct": pct,
            "high": quote.get("high") or item.get("high") or close,
            "low": quote.get("low") or item.get("low") or close,
            "volume": quote.get("volume") or item.get("volume") or 0,
            "source": quote.get("source") or "TWSE MIS 最近有效報價",
            "updated_at": quote.get("updated_at") or item.get("updated_at"),
            "fetched_at": quote.get("fetched_at") or item.get("fetched_at"),
            "quote_updated_at": quote.get("quote_updated_at") or item.get("quote_updated_at"),
            "trade_at": quote.get("trade_at") or item.get("trade_at"),
            "previous_close": quote.get("previous_close") or item.get("previous_close"),
            "has_live_trade_price": bool(quote.get("has_live_trade_price", item.get("has_live_trade_price", True))),
            "close_is_final": bool(quote.get("close_is_final")),
            "close_date": quote.get("close_date") or item.get("close_date"),
            "close_time": quote.get("close_time") or item.get("close_time"),
        })
        dates = list(item.get("close_dates") or [])
        closes = list(item.get("closes") or [])
        highs = list(item.get("highs") or [])
        lows = list(item.get("lows") or [])
        volumes = list(item.get("volumes") or [])
        adj_closes = list(item.get("adj_closes") or [])
        # 官方現價只替換／補上最後一根；不重算或破壞先前已保存的歷史日線。
        if dates and dates[-1] == today:
            idx = len(dates) - 1
            if idx < len(closes): closes[idx] = close
            else: closes.append(close)
            if idx < len(highs): highs[idx] = item["high"]
            else: highs.append(item["high"])
            if idx < len(lows): lows[idx] = item["low"]
            else: lows.append(item["low"])
            if idx < len(volumes): volumes[idx] = item["volume"]
            else: volumes.append(item["volume"])
            if idx < len(adj_closes): adj_closes[idx] = close
            else: adj_closes.append(close)
        else:
            dates.append(today)
            closes.append(close)
            highs.append(item["high"])
            lows.append(item["low"])
            volumes.append(item["volume"])
            adj_closes.append(close)
        item["close_dates"] = dates
        item["closes"] = closes
        item["highs"] = highs
        item["lows"] = lows
        item["volumes"] = volumes
        item["adj_closes"] = adj_closes
        result[code] = item

    # Restore a saved official quote from earlier TODAY when the current MIS poll omitted a
    # symbol. The persistent history cache is not itself a quote source: only entries carrying
    # TWSE MIS provenance, today's trade date, and a valid same-day timestamp qualify.
    if user_id is not None:
        restored_today_quotes = {}
        today_key = today.strftime("%Y%m%d")
        for code, item in result.items():
            if not isinstance(item, dict):
                continue
            source = str(item.get("source") or "")
            if "MIS" not in source.upper() and "TWSE" not in source.upper():
                continue
            close_date = str(item.get("close_date") or "").replace("-", "")[:8]
            if close_date != today_key:
                continue
            try:
                close = float(item.get("close") or 0)
                pct = float(item.get("pct"))
                previous_close = float(item.get("previous_close") or 0)
                if previous_close <= 0 and abs(1.0 + pct / 100.0) > 1e-9:
                    previous_close = close / (1.0 + pct / 100.0)
            except (TypeError, ValueError, ZeroDivisionError):
                continue
            quote = {
                "close": close, "previous_close": previous_close, "pct": pct,
                "close_date": close_date, "close_time": item.get("close_time"),
                "updated_at": item.get("quote_updated_at") or item.get("updated_at"),
                "fetched_at": item.get("fetched_at"),
                "quote_updated_at": item.get("quote_updated_at") or item.get("updated_at"),
                "trade_at": item.get("trade_at"),
                "has_live_trade_price": True,
                "close_is_final": bool(item.get("close_is_final")),
                "source": source,
            }
            if _mis_quote_is_current_for_contribution(quote):
                restored_today_quotes[str(code)] = quote
        if restored_today_quotes:
            _sticky_home_quotes(user_id, restored_today_quotes)

    return result


def _homepage_quote_period_token():
    day, session = _realtime_cache_period()
    return f"{day}:{session}"


def _homepage_history_stale(fetched_at, series_period, period, period_matches=True, now=None):
    """歷史日線要不要在背景重抓；晚上抓好的到隔天開盤前都一樣，不算舊。"""
    if not fetched_at or not series_period:
        return True
    if saved_after_last_close(fetched_at, _HOMEPAGE_QUOTE_SETTLED):
        return False
    return ((time.time() if now is None else now) - fetched_at >= _HOMEPAGE_QUOTE_MAP_REFRESH_AFTER
            or not period_matches or series_period != period)


def _homepage_quote_has_history(item):
    if not isinstance(item, dict):
        return False
    try:
        if float(item.get("close") or 0) <= 0:
            return False
    except (TypeError, ValueError):
        return False
    closes = item.get("closes") or []
    dates = item.get("close_dates") or []
    return isinstance(closes, list) and isinstance(dates, list) and len(closes) >= 2 and len(dates) >= 2


def _homepage_quote_attach_freshness(prices, now=None, default_fetched_at=None,
                                     period_matches=True, current_period=None):
    """Mark cached history visibly stale without altering prices/returns."""
    now = time.time() if now is None else float(now)
    tagged = {}
    for code, raw in (prices or {}).items():
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        try:
            fetched_at = float(item.get("_history_fetched_at") or default_fetched_at or 0)
        except (TypeError, ValueError):
            fetched_at = 0
        age = max(0.0, now - fetched_at) if fetched_at > 0 else _HOMEPAGE_QUOTE_MAP_MAX_STALE + 1
        series_period = item.get("_history_period")
        stale = _homepage_history_stale(fetched_at, series_period, current_period or series_period, period_matches, now)
        item["_history_fetched_at"] = fetched_at or None
        item["_history_period"] = series_period
        item["_history_cache_age_seconds"] = int(age) if fetched_at else None
        item["_history_cache_stale"] = bool(stale)
        tagged[str(code)] = item
    return tagged


def _homepage_global_history_cache(codes, max_age_seconds=None):
    """Reuse a recent 3mo series cached by another page/user in this worker."""
    codes = list(dict.fromkeys(str(c).strip() for c in (codes or []) if c))
    if not codes:
        return {}
    max_age = _HOMEPAGE_QUOTE_MAP_MAX_STALE if max_age_seconds is None else float(max_age_seconds)
    now = time.time()
    found = {}
    with _realtime_cache_lock:
        for code in codes:
            prefix = f"{code}:3mo:"
            candidates = []
            for key, entry in _realtime_cache.items():
                if not str(key).startswith(prefix) or not isinstance(entry, dict):
                    continue
                try:
                    at = float(entry.get("at") or 0)
                except (TypeError, ValueError):
                    at = 0
                if at <= 0 or now - at > max_age:
                    continue
                item = entry.get("data")
                if _homepage_quote_has_history(item):
                    candidates.append((at, str(key), item))
            if candidates:
                at, chosen_key, item = max(candidates, key=lambda x: x[0])
                value = dict(item)
                # The real fetch timestamp may differ from the cache-entry timestamp when
                # the series has been seeded from a persistent snapshot. Preserve it if present.
                value.setdefault("_history_fetched_at", at)
                try:
                    parts = chosen_key.split(":", 3)
                    if len(parts) >= 4:
                        value.setdefault("_history_period", parts[2] + ":" + parts[3])
                except Exception:
                    pass
                found[code] = value
    return found


def _schedule_homepage_quote_history_refresh(uid, codes, existing_prices=None,
                                             refresh_codes=None, reason="stale"):
    """Refresh selected 3mo series off the request path; only two refresh jobs run at once."""
    codes = list(dict.fromkeys(str(c).strip() for c in (codes or []) if c))
    target = list(dict.fromkeys(str(c).strip() for c in (refresh_codes or codes) if c))
    if not codes or not target:
        return False
    uid_key = str(uid)
    with _HOMEPAGE_QUOTE_REFRESH_LOCK:
        if uid_key in _HOMEPAGE_QUOTE_REFRESHING:
            return False
        _HOMEPAGE_QUOTE_REFRESHING.add(uid_key)

    base_prices = {str(k): dict(v) for k, v in (existing_prices or {}).items()
                   if isinstance(v, dict)}
    started_at = time.time()

    def worker():
        try:
            time.sleep(_HOMEPAGE_QUOTE_REFRESH_DELAY)
            t0 = time.monotonic()
            fresh = get_realtime_stocks_bulk(
                target, workers=min(2, max(1, len(target))), rng="3mo",
                force_refresh=True, mis_force=False, skip_mis=True, request_timeout=5)
            updated = {}
            for code, item in (fresh or {}).items():
                if _homepage_quote_has_history(item):
                    value = dict(item)
                    value["_history_fetched_at"] = time.time()
                    value["_history_period"] = _homepage_quote_period_token()
                    value.pop("_history_cache_stale", None)
                    value.pop("_history_cache_age_seconds", None)
                    updated[str(code)] = value
            with _HOMEPAGE_QUOTE_MAP_LOCK:
                current = _HOMEPAGE_QUOTE_MAP_CACHE.get(uid_key) or {}
                merged = {str(k): dict(v) for k, v in base_prices.items()
                          if isinstance(v, dict)}
                # Existing in-process entries may be fresher than a persisted copy read by
                # another request. Preserve current memory, then overlay newly fetched data.
                merged.update({str(k): dict(v) for k, v in (current.get("prices") or {}).items()
                               if isinstance(v, dict)})
                merged.update(updated)
                # Keep the historical series for all current holdings if the refresh was partial.
                effective_codes = list(dict.fromkeys(codes + list(merged.keys())))
                complete = bool(codes) and all(code in merged and _homepage_quote_has_history(merged[code])
                                               for code in codes)
                _HOMEPAGE_QUOTE_MAP_CACHE[uid_key] = {
                    "at": time.monotonic(),
                    "signature": tuple(sorted(effective_codes)),
                    "period": _homepage_quote_period_token(),
                    "prices": merged,
                }
            if complete:
                _save_homepage_quote_map_async(uid_key, codes, merged)
            print("⚡ 行情歷史背景刷新完成 uid=%s updated=%s/%s elapsed=%.0fms reason=%s" % (
                uid_key, len(updated), len(target), (time.monotonic()-t0)*1000, reason), flush=True)
        except Exception as exc:
            print("⚠️ 行情歷史背景刷新失敗 uid=%s reason=%s error=%s" % (
                uid_key, reason, type(exc).__name__), flush=True)
        finally:
            with _HOMEPAGE_QUOTE_REFRESH_LOCK:
                _HOMEPAGE_QUOTE_REFRESHING.discard(uid_key)

    try:
        _HOMEPAGE_QUOTE_REFRESH_POOL.submit(worker)
        print("↻ 行情歷史背景刷新已排程 uid=%s target=%s reason=%s" % (
            uid_key, len(target), reason), flush=True)
        return True
    except Exception as exc:
        with _HOMEPAGE_QUOTE_REFRESH_LOCK:
            _HOMEPAGE_QUOTE_REFRESHING.discard(uid_key)
        print("⚠️ 行情歷史背景刷新排程失敗：%s" % type(exc).__name__, flush=True)
        return False


def _get_homepage_prices_cached(uid, codes, refresh_official=True):
    """Use a usable cached series immediately; refresh stale history asynchronously.

    Live MIS prices are intentionally optional here. Page routes pass refresh_official=False
    and the dedicated intraday API updates current prices after the page is interactive.
    Only a true cold/missing-history path fetches a missing series synchronously, because
    returning a made-up or silently incomplete holding value would be worse than one cold miss.
    """
    codes = list(dict.fromkeys(str(c).strip() for c in (codes or []) if c))
    if not codes:
        return {}
    uid_key = str(uid)
    signature = tuple(sorted(codes))
    period = _homepage_quote_period_token()
    now_mono, now_wall = time.monotonic(), time.time()
    combined = {}
    memory_age = None
    memory_period_matches = True

    # First take any usable per-user series, even if the exact holdings signature changed.
    # That lets us reuse overlapping stocks after adding/selling one position.
    with _HOMEPAGE_QUOTE_MAP_LOCK:
        memory = _HOMEPAGE_QUOTE_MAP_CACHE.get(uid_key)
        if memory:
            try:
                memory_age = max(0.0, now_mono - float(memory.get("at") or 0))
            except (TypeError, ValueError):
                memory_age = None
            memory_period_matches = memory.get("period") == period
            stored_prices = memory.get("prices") or {}
            for code in codes:
                item = stored_prices.get(code)
                if _homepage_quote_has_history(item):
                    combined[code] = dict(item)

    # After a worker restart or after the per-user map misses one ticker, this small in-proc
    # cache may already have the same market-wide series from the screener or another page.
    global_prices = _homepage_global_history_cache([c for c in codes if c not in combined])
    combined.update(global_prices)

    # An existing full series is returned without DB/HTTP waits, even if it needs refreshing.
    if all(code in combined for code in codes):
        stale_codes = []
        for code in codes:
            item = combined[code]
            try:
                fetched_at = float(item.get("_history_fetched_at") or 0)
            except (TypeError, ValueError):
                fetched_at = 0
            series_period = (combined.get(code) or {}).get("_history_period")
            if _homepage_history_stale(fetched_at, series_period, period, memory_period_matches, now_wall):
                stale_codes.append(code)
        tagged = _homepage_quote_attach_freshness(
            {code: combined[code] for code in codes}, now=now_wall,
            period_matches=memory_period_matches, current_period=period)
        if stale_codes:
            _schedule_homepage_quote_history_refresh(uid_key, codes, combined,
                                                     refresh_codes=stale_codes,
                                                     reason="memory-stale-or-period-change")
        with _HOMEPAGE_QUOTE_MAP_LOCK:
            previous = _HOMEPAGE_QUOTE_MAP_CACHE.get(uid_key) or {}
            merged = dict(previous.get("prices") or {})
            merged.update({code: dict(item) for code, item in tagged.items()})
            _HOMEPAGE_QUOTE_MAP_CACHE[uid_key] = {
                "at": previous.get("at", now_mono),
                "signature": tuple(sorted(set(previous.get("signature") or ()) | set(codes))),
                "period": period,
                "prices": merged,
            }
        print("⚡ 行情歷史快取命中 uid=%s hit=%s/%s age=%.0fs stale=%s" % (
            uid_key, len(codes), len(codes), memory_age if memory_age is not None else -1,
            len(stale_codes)), flush=True)
        if refresh_official:
            tagged = _homepage_merge_official_quotes(tagged, codes)
        return tagged

    # If per-user memory is incomplete, load the persistent map with a seven-day stale-while-
    # revalidate limit. Historical prices are still useful for a first paint; current price is
    # updated separately through official MIS, and an old history map is refreshed in background.
    snapshot = None
    snapshot_age = None
    try:
        snapshot = _load_shared_data_snapshot(
            _homepage_quote_snapshot_key(uid), max_age_seconds=_HOMEPAGE_QUOTE_MAP_MAX_STALE)
        if snapshot:
            computed_at = snapshot.get("computed_at")
            if computed_at:
                computed_at = (computed_at if computed_at.tzinfo else computed_at.replace(tzinfo=timezone.utc))
                snapshot_age = max(0.0, (datetime.now(timezone.utc) - computed_at).total_seconds())
            restored = _homepage_quote_map_restore(snapshot.get("payload") or {}, codes) or {}
            default_saved_at = None
            payload = snapshot.get("payload") or {}
            try:
                default_saved_at = float(payload.get("saved_at") or (computed_at.timestamp() if computed_at else 0))
            except (TypeError, ValueError, AttributeError):
                default_saved_at = 0
            snapshot_period = payload.get("cache_period")
            snapshot_period_matches = bool(snapshot_period and snapshot_period == period)
            for code, item in restored.items():
                if code not in combined:
                    value = dict(item)
                    if not value.get("_history_fetched_at") and default_saved_at:
                        value["_history_fetched_at"] = default_saved_at
                    combined[code] = value
            # Persisted map from V260 has no cache_period; treat it as revalidation-worthy once.
            if snapshot_age is None:
                snapshot_age = _HOMEPAGE_QUOTE_MAP_MAX_STALE + 1
            stale_codes = []
            for code in codes:
                item = combined.get(code) or {}
                try:
                    fetched_at = float(item.get("_history_fetched_at") or default_saved_at or 0)
                except (TypeError, ValueError):
                    fetched_at = 0
                series_period = (combined.get(code) or {}).get("_history_period")
                if _homepage_history_stale(fetched_at, series_period, period, snapshot_period_matches, now_wall):
                    stale_codes.append(code)
            if stale_codes:
                _schedule_homepage_quote_history_refresh(
                    uid_key, codes, combined, refresh_codes=stale_codes,
                    reason="persistent-stale-or-period-change")
            print("⚡ 持久行情快照命中 uid=%s hit=%s/%s snapshot_age=%.0fs" % (
                uid_key, sum(1 for code in codes if code in combined), len(codes), snapshot_age), flush=True)
    except Exception as exc:
        print("⚠️ 首頁行情快照讀取失敗，先用程序快取：%s" % type(exc).__name__, flush=True)

    # If only some symbols were available from user/global snapshots, fetch only the missing
    # series. This rare path protects valuation correctness after a new holding is added.
    missing = [code for code in codes if not _homepage_quote_has_history(combined.get(code))]
    if missing:
        fetch_started = time.monotonic()
        print("↻ 行情歷史冷缺漏補抓 codes=%s count=%s" % (",".join(missing[:12]), len(missing)), flush=True)
        try:
            try:
                _load_stock_info_file_cache()
            except Exception:
                pass
            market_map = _market_cache.get("map") or {}
            suffixes = {}
            for code in missing:
                market = str(market_map.get(code) or "").strip().lower()
                if market in ("上市", "twse", "listed", "tw"):
                    suffixes[code] = ".TW"
                elif market in ("上櫃", "上柜", "tpex", "otc", "two"):
                    suffixes[code] = ".TWO"
            fetched = get_realtime_stocks_bulk(
                missing, workers=min(6, max(1, len(missing))), rng="3mo",
                market_suffix=suffixes or None, mis_force=False, skip_mis=True,
                request_timeout=5)
            for code, item in (fetched or {}).items():
                if _homepage_quote_has_history(item):
                    value = dict(item)
                    value["_history_fetched_at"] = time.time()
                    value["_history_period"] = period
                    combined[str(code)] = value
        except Exception as exc:
            print("⚠️ 行情歷史缺漏補抓失敗：%s" % type(exc).__name__, flush=True)
        print("⏱️ 行情歷史缺漏補抓 %.0fms updated=%s/%s" % (
            (time.monotonic()-fetch_started)*1000,
            sum(1 for code in missing if code in combined), len(missing)), flush=True)

    # Do not calculate portfolio weights from a partial quote set. If a true cold cache still
    # cannot supply some history after fetch, keep the old behaviour (None entries are excluded
    # from this map) so the existing renderer shows missing quote state rather than fake prices.
    usable = {code: dict(combined[code]) for code in codes
              if _homepage_quote_has_history(combined.get(code))}
    all_available = all(code in usable for code in codes)
    if all_available:
        for code in codes:
            usable[code].setdefault("_history_fetched_at", now_wall)
            usable[code].setdefault("_history_period", period)
            series_period = usable[code].get("_history_period")
            usable[code]["_history_cache_stale"] = _homepage_history_stale(
                float(usable[code].get("_history_fetched_at") or now_wall), series_period, period, now=now_wall)
        with _HOMEPAGE_QUOTE_MAP_LOCK:
            previous = _HOMEPAGE_QUOTE_MAP_CACHE.get(uid_key) or {}
            merged = dict(previous.get("prices") or {})
            merged.update(usable)
            _HOMEPAGE_QUOTE_MAP_CACHE[uid_key] = {
                "at": time.monotonic(),
                "signature": tuple(sorted(set(previous.get("signature") or ()) | set(codes))),
                "period": period,
                "prices": merged,
            }
        # Snapshot persistence is background-only; never add a JSONB write to this page's latency.
        if snapshot is None or snapshot_age is None or snapshot_age > _HOMEPAGE_QUOTE_MAP_REFRESH_AFTER:
            _save_homepage_quote_map_async(uid_key, codes, usable)
    else:
        print("⚠️ 行情資料仍不完整 uid=%s missing=%s" % (
            uid_key, ",".join(code for code in codes if code not in usable)), flush=True)

    if refresh_official and usable:
        usable = _homepage_merge_official_quotes(usable, codes)
    return usable


def _get_homepage_render_prices(uid, codes):
    """Page HTML uses cached history plus validated local quotes, never live MIS retries."""
    history = _get_homepage_prices_cached(uid, codes, refresh_official=False)
    return _homepage_merge_official_quotes(
        history, codes, user_id=uid, force_refresh=False, allow_network=False)


def _same_day_home_quote_map(uid, codes=None):
    # Fast in-memory view of official quotes from today only.
    requested = set(str(code).strip() for code in (codes or []) if str(code).strip())
    result = {}
    try:
        result.update(_sticky_home_quotes(uid, {}))
    except Exception:
        pass
    today_iso = taiwan_today().isoformat()
    with _realtime_cache_lock:
        if _TWSE_MIS_CACHE.get("day") == today_iso:
            for code, quote in (_TWSE_MIS_CACHE.get("data") or {}).items():
                if isinstance(quote, dict) and str(quote.get("close_date") or "").replace("-", "")[:8] == taiwan_today().strftime("%Y%m%d"):
                    result.setdefault(str(code), dict(quote))
    return {code: quote for code, quote in result.items()
            if (not requested or code in requested) and _mis_quote_is_current_for_contribution(quote)}
