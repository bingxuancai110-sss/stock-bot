"""選股計算：黑馬與雷達名單、快照保存與背景更新。"""
import json
import re
import threading
import time
from background_jobs import _BACKGROUND_JOB_EXECUTOR, _background_work_memory_safe
from datetime import date, datetime, timezone
from db_core import get_db_connection, release_db_connection
from futures_snapshot import _taiex_reduction_connect
from industry_data import get_industry_momentum
from institutional_flows import (
    _t86_cache, fetch_institutional_data, get_consecutive_days_batch, get_cumulative_net_buy,
)
from monthly_revenue import fetch_monthly_revenue
from pick_records import (
    RADAR_SCAN_POLICY_VERSION, RADAR_SCHEDULED_DEEP_SCAN_LIMIT, _load_persisted_screener_snapshot,
    _radar_snapshot_matches_policy, _screener_empty_result_has_scan_evidence,
)
from premarket_changes import _normalise_pick_rows, _radar_events
from price_history import _workbench_number
from stock_quotes import (
    _fetch_twse_mis_quotes, _fetch_yahoo_spark_bulk, get_industry_map, get_market_map,
    get_realtime_stocks_bulk, industry_name, stock_display_name,
)
from stock_scores import (
    calc_turnover_billion, golden_cross_state, macd_cross_state, score_stock_by_category, stock_category,
)
from stock_valuation import fetch_valuation
from today_changes import _jsonable
from trade_fees import is_etf
from tw_calendar import TW_TZ, _is_taiwan_intraday_window, is_twse_trading_day, taiwan_now, taiwan_today


RADAR_DEEP_SCAN_LIMIT = 240

RADAR_PRICE_BATCH_SIZE = 4

RADAR_LIGHT_SCAN_RESERVE_MB = 40  # bounded single-process scans; rechecked between small batches


def _radar_live_cache_is_fresh(snapshot, max_age_seconds=None):
    """檢查記憶體內盤中快取的完成時間，避免把過期即時資料當新資料。"""
    if not isinstance(snapshot, dict) or not snapshot.get("radar_live"):
        return True
    finished = snapshot.get("scan_finished_at")
    if not finished:
        return False
    try:
        text = str(finished).replace("Z", "+00:00")
        computed_at = datetime.fromisoformat(text)
        if computed_at.tzinfo is None:
            computed_at = computed_at.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - computed_at).total_seconds()
        limit = float(max_age_seconds or RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
        return 0 <= age <= limit
    except (TypeError, ValueError, OverflowError):
        return False


def _load_today_screener_score_changes(mode):
    """讀取今日同一標的最新一次分數變化；只供詳細頁顯示，不參與評分。"""
    if str(mode).strip() not in ("blackhorse", "radar"):
        return {}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT code, changed_at, old_score, new_score, old_factors, new_factors
            FROM screener_score_change_history
            WHERE mode = %s AND snapshot_date = %s
            ORDER BY changed_at DESC, change_id DESC
        """, (str(mode).strip(), taiwan_today()))
        rows = cur.fetchall()
        cur.close()
    except Exception as exc:
        print(f"⚠️ 讀取今日選股分數變化失敗 {mode}: {exc}")
        rows = []
    finally:
        release_db_connection(conn)
    out = {}
    for code, changed_at, old_score, new_score, old_factors, new_factors in rows:
        key = str(code or '').strip()
        if not key or key in out:
            continue
        out[key] = {
            "changed_at": str(changed_at or ""),
            "old_score": _workbench_number(old_score),
            "new_score": _workbench_number(new_score),
            "old_factors": old_factors if isinstance(old_factors, dict) else {},
            "new_factors": new_factors if isinstance(new_factors, dict) else {},
        }
    return out

RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS = 10 * 60

# Consumers may use a live snapshot for up to 10 minutes, but the 10-minute cron
# should consider it due after 7 minutes to absorb cron jitter and avoid every-other-run skips.
RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS = RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS

RADAR_LIVE_SNAPSHOT_REFRESH_DUE_SECONDS = 7 * 60

# Blackhorse uses slower-moving fundamentals/institutional aggregates; refresh at most
# every 30 minutes during market hours rather than rescanning the full candidate pool
# on every 10-minute radar tick.
BLACKHORSE_INTRADAY_REFRESH_INTERVAL_SECONDS = 30 * 60


def _load_recent_live_radar_snapshot(max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS):
    """讀取獨立盤中雷達快照；不把它混進收盤 radar 快照。"""
    snapshot = _load_persisted_screener_snapshot("radar_live")
    if not snapshot:
        return None
    computed_at = snapshot.get("computed_at")
    if computed_at:
        try:
            if computed_at.tzinfo is None:
                computed_at = computed_at.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - computed_at).total_seconds()
            if age < 0 or age > float(max_age_seconds):
                return None
        except (AttributeError, TypeError, ValueError):
            return None
    meta = snapshot.get("source_meta") or {}
    if isinstance(meta, dict):
        snapshot["scan_universe_count"] = meta.get("scan_universe_count")
        snapshot["scan_finished_at"] = meta.get("scan_finished_at")
        snapshot["radar_diagnostics"] = meta.get("radar_diagnostics") or {}
    return snapshot


def _save_persisted_screener_snapshot(mode, rows, skipped, momentum,
                                      source_date=None, source_meta=None):
    """保存完整選股結果。來源日不明時仍跨 worker 保存，但絕不將計算日冒充行情日。"""
    mode = str(mode).strip()
    if mode not in ("blackhorse", "radar", "radar_live") or rows is None:
        return False
    confirmed_source_date = source_date or _screener_source_date()
    computed_at_local = taiwan_now()
    # snapshot_date 在舊 schema 中是必要索引欄位；若來源日未知，以計算日作 DB 索引，
    # 並用 source_meta 明確標記「行情來源日期未確認」。讀取端會還原 source_date=None。
    storage_date = confirmed_source_date or computed_at_local.date()
    if not confirmed_source_date:
        print(f"⚠️ 選股快照 {mode} 行情來源日未確認；仍保存計算結果供其他 worker 讀取，UI 必須標示未標日期", flush=True)
    # New Blackhorse observations belong to the time we computed them, not
    # yesterday's institution data date (which would backdate today's prices).
    if mode == "blackhorse" and (source_meta or {}).get("blackhorse_policy") == 1:
        storage_date = computed_at_local.date()
    effective_date = storage_date
    old_rows = []
    conn = get_db_connection()
    try:
        old_cur = conn.cursor()
        old_cur.execute("SELECT snapshot_date, rows_json FROM screener_result_snapshots WHERE mode = %s", (mode,))
        old_rec = old_cur.fetchone()
        old_snapshot_date = old_rec[0] if old_rec else None
        old_cur.close()
        # 來源逾時時偶爾會產生空清單。沒有可信的完整雷達診斷，就不能覆蓋上一份有效資料。
        if not rows:
            empty_candidate = {
                "rows": rows,
                "source_meta": source_meta if isinstance(source_meta, dict) else {},
                "radar_diagnostics": ((source_meta or {}).get("radar_diagnostics")
                                      if isinstance(source_meta, dict) else {}),
                "scan_finished_at": ((source_meta or {}).get("scan_finished_at")
                                     if isinstance(source_meta, dict) else None),
            }
            empty_is_valid = _screener_empty_result_has_scan_evidence(mode, empty_candidate)
            if not empty_is_valid:
                old_count = len(old_rec[1]) if old_rec and len(old_rec) > 1 and isinstance(old_rec[1], list) else 0
                print(f"⚠️ 選股快照 {mode} 本次結果為無效空清單；保留既有 {old_count} 檔快照，不覆蓋")
                release_db_connection(conn)
                return False
        # 只有同一天的前一份快照，才算「今日分數變化」。跨日不誤判。
        if old_rec and len(old_rec) > 1 and isinstance(old_rec[1], list):
            old_rows = old_rec[1]
    except Exception as exc:
        print(f"⚠️ 讀取舊選股快照供分數差異比較失敗 {mode}: {exc}")
        old_rows = []
    try:
        old_by_code = {str(x.get("code") or ""): x for x in old_rows if isinstance(x, dict)}
        same_day_previous = bool((confirmed_source_date or (mode == "blackhorse" and (source_meta or {}).get("blackhorse_policy") == 1)) and old_snapshot_date and str(old_snapshot_date) == str(storage_date))
        for new_row in rows if isinstance(rows, list) else []:
            if not same_day_previous:
                break
            if not isinstance(new_row, dict):
                continue
            code = str(new_row.get("code") or "").strip()
            if not code or code not in old_by_code:
                continue
            old_row = old_by_code.get(code) or {}
            keys = ("rev", "val", "mom", "streak_score", "chip")
            old_f = {k: old_row.get(k) for k in keys}
            new_f = {k: new_row.get(k) for k in keys}
            old_score = old_row.get("score")
            new_score = new_row.get("score")
            changed = (old_score != new_score or any(old_f[k] != new_f[k] for k in keys))
            if not changed:
                continue
            cur2 = conn.cursor()
            cur2.execute("""
                INSERT INTO screener_score_change_history
                    (mode, code, snapshot_date, old_score, new_score, old_factors, new_factors)
                VALUES (%s, %s, %s, %s, %s, CAST(%s AS JSONB), CAST(%s AS JSONB))
            """, (mode, code, effective_date, old_score, new_score,
                    json.dumps(_jsonable(old_f), ensure_ascii=False),
                    json.dumps(_jsonable(new_f), ensure_ascii=False)))
            cur2.close()
        # Commit score changes together with the replacement snapshot below.
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ 保存選股分數變化歷史失敗 {mode}: {exc}")
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO screener_result_snapshots
                (mode, snapshot_date, computed_at, rows_json,
                 skipped_liquidity, momentum_json, source_meta)
            VALUES (%s, %s, NOW(), CAST(%s AS JSONB), %s,
                    CAST(%s AS JSONB), CAST(%s AS JSONB))
            ON CONFLICT (mode) DO UPDATE SET
                snapshot_date = EXCLUDED.snapshot_date,
                computed_at = EXCLUDED.computed_at,
                rows_json = EXCLUDED.rows_json,
                skipped_liquidity = EXCLUDED.skipped_liquidity,
                momentum_json = EXCLUDED.momentum_json,
                source_meta = EXCLUDED.source_meta
            """,
            (mode, storage_date,
             json.dumps(_jsonable(rows), ensure_ascii=False,
                        separators=(",", ":")), int(skipped or 0),
             json.dumps(_jsonable(momentum if isinstance(momentum, dict) else {}),
                        ensure_ascii=False, separators=(",", ":")),
            json.dumps({"source": "warmup_or_screener", "mode": mode,
                         "row_count": len(rows), **(source_meta or {}),
                         "source_date_confirmed": bool(confirmed_source_date),
                         "source_data_date": (str(confirmed_source_date) if confirmed_source_date else None),
                         "computed_at": computed_at_local.isoformat()},
                       ensure_ascii=False, separators=(",", ":"))),
        )
        conn.commit()
        cur.close()
        return True
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ 保存選股持久化快照失敗 {mode}: {exc}")
        return False
    finally:
        release_db_connection(conn)

# 選股結果快取。每個 mode 一份，存的是「還沒套使用者篩選條件」的完整清單。
# 這一頁真正花時間的是抓上百檔報價與評分，而那份結果對所有使用者、
# 所有篩選條件都是同一份——排序、筆數、產業、類股全是在既有清單上做取捨。
# 沒有快取的話，使用者每動一次下拉選單就要重跑一次全部流程（數十秒），
# 那才是最勸退的地方：第一次慢還能接受，每調一個條件都慢就不會有人用了。
_screener_cache = {}

SCREENER_CACHE_SECONDS = 300   # 盤中五分鐘內的報價差異對選股結論沒有影響

_screener_compute_lock = threading.Lock()


def _screener_source_date():
    """以法人實際資料日作為選股快照來源日；無法判斷時才退回台灣今日。"""
    raw = _t86_cache.get("data_date") if isinstance(_t86_cache, dict) else None
    if isinstance(raw, date):
        return raw
    text = str(raw or "").strip()
    if len(text) == 8 and text.isdigit():
        try:
            return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
        except ValueError:
            pass
    return None


def _screener_snapshot_valid_for_today(snapshot):
    """判斷選股快照是否仍對應最近可確認的市場資料日。

    台股遇到國定假日／補假時，最近交易日可能距離今天超過 3 個日曆日。
    盤前、盤後與休市日可沿用「目前已確認的最新法人資料日」快照；盤中則
    不可用前一交易日快照冒充當日資料。來源日期仍會在 UI 明確顯示。
    """
    source_date = snapshot.get("source_date") if snapshot else None
    if not isinstance(source_date, (date, datetime, str)) or not source_date:
        # 來源日期未確認的快照只允許在非盤中作為「來源日未標示」的暫用結果；
        # 以 computed_at 限制保存時間，不把它當行情日期，也不在盤中遮住即時資料。
        if _is_taiwan_intraday_window():
            return False
        computed_at = snapshot.get("computed_at") if isinstance(snapshot, dict) else None
        try:
            if isinstance(computed_at, str):
                computed_at = datetime.fromisoformat(computed_at.replace("Z", "+00:00"))
            if not isinstance(computed_at, datetime):
                return False
            if computed_at.tzinfo is None:
                computed_at = computed_at.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - computed_at.astimezone(timezone.utc)).total_seconds()
            return 0 <= age <= 7 * 86400 and bool(snapshot.get("rows"))
        except (TypeError, ValueError, OverflowError):
            return False
    if isinstance(source_date, datetime):
        source_date = source_date.date()
    if isinstance(source_date, str):
        try:
            source_date = date.fromisoformat(source_date[:10])
        except ValueError:
            return False
    if not isinstance(source_date, date):
        return False

    today = taiwan_today()
    if source_date == today:
        return True
    if source_date > today:
        return False

    # 交易時段內必須是今天的資料，避免舊快照遮住盤中更新。
    now = taiwan_now()
    if _is_taiwan_intraday_window(now):
        return False

    # 假日、補假與盤前／盤後：只接受目前法人快取已確認的最新資料日。
    # 例如國慶補假後的星期一早上，最近交易日仍可能是上星期四。
    latest_confirmed = _screener_source_date()
    if latest_confirmed and source_date == latest_confirmed:
        return True

    # 沒有法人來源日可比較時，保留週末的短期回退，但不擴大一般工作日範圍。
    return (today.weekday() >= 5 and
            (today - source_date).days <= SCREENER_STALE_SNAPSHOT_MAX_AGE_SECONDS // 86400)


def _radar_equity_universe(ind_map, inst):
    """個股候選池不包含 ETF；不能只用四位數判斷個股。"""
    return sorted({str(code).strip() for code in set(ind_map) | set(inst)
                   if re.fullmatch(r"\d{4}", str(code).strip())
                   and not is_etf(str(code).strip())})


def _iter_screener_pool_prices(pool, mode, workers, market_map, force_refresh):
    """Bound in-flight history responses, not the total radar candidate coverage."""
    batch_size = RADAR_PRICE_BATCH_SIZE  # bounded for Radar AND Blackhorse
    radar_quotes = None
    deadline = time.monotonic() + 180 if mode == "blackhorse" else None
    for offset in range(0, len(pool), batch_size):
        if deadline and time.monotonic() >= deadline:
            raise RuntimeError("黑馬行情逾時，保留原快照並等待下一輪重試")
        if not _background_work_memory_safe(reserve_mb=RADAR_LIGHT_SCAN_RESERVE_MB, label=f"選股分批掃描 {mode}"):
            # Do not publish a partial ranking over the previous saved snapshot.
            raise RuntimeError("選股分批掃描暫停：記憶體餘裕不足，保留原快照")
        batch = pool[offset:offset + batch_size]
        options = {}
        if mode in ("radar", "blackhorse"):
            if radar_quotes is None:
                try:
                    radar_quotes = _fetch_twse_mis_quotes(
                        [code for code, _info in pool], market_suffix=market_map,
                        force_refresh=force_refresh, quick_mode=True)
                except Exception as exc:
                    print(f"⚠️ 選股整批官方即時行情暫缺：{type(exc).__name__}", flush=True)
                    radar_quotes = {}
                print(f"選股整批官方行情 {len(radar_quotes)}/{len(pool)}；缺漏保留實際 Yahoo 來源標示", flush=True)
            options = {"skip_mis": True,
                       "quote_overrides": {code: radar_quotes[code] for code, _info in batch if code in radar_quotes}}
        if mode == "blackhorse":options["request_timeout"] = 5
        prices = get_realtime_stocks_bulk(
            [code for code, _info in batch],
            workers=min(2, workers),
            rng="3mo", market_suffix=market_map or None,
            force_refresh=force_refresh or mode == "radar",
            cache_result=False, **options)
        for code, info in batch:
            yield code, info, prices.get(code)
        del prices
        if mode == "radar":
            print("雷達候選進度 %s/%s" % (min(offset + batch_size, len(pool)), len(pool)), flush=True)


def compute_screener_rows(mode, inst=None, revenue=None, valuation=None,
                          ind_map=None, persist=True, force_refresh=False,
                          radar_deep_limit=None, persist_live=False,
                          price_workers=None):
    """
    算出某個模式的完整候選清單。回傳 (rows, 因流動性被排除的檔數, 產業動能)。
    結果快取 5 分鐘，讓調整篩選條件變成瞬間反應。

    路由若已經先取過共享資料，可以直接傳入，避免同一個請求
    在 route 與計算函式之間重複呼叫法人／產業資料。
    """
    now = time.time()
    cache_ttl = 60 if force_refresh else SCREENER_CACHE_SECONDS
    hit = _screener_cache.get(mode)
    if hit and not force_refresh and now - hit["at"] < cache_ttl:
        return hit["rows"], hit["skipped"], hit["momentum"]

    # Render 重啟或切到另一個 worker 時，先讀 warmup 的持久化完整結果。
    # 只有呼叫端沒有明確帶入共享資料時才命中，避免傳入最新法人資料卻被舊快照攔截。
    can_use_persisted = (not force_refresh and all(value is None for value in
                            (inst, revenue, valuation, ind_map)))
    persisted = (_load_persisted_screener_snapshot(mode)
                 if can_use_persisted else None)
    if persisted is not None and _screener_snapshot_valid_for_today(persisted):
        _screener_cache[mode] = {
            "at": now, "rows": persisted["rows"],
            "skipped": persisted["skipped"], "momentum": persisted["momentum"],
            "source_date": persisted.get("source_date"),
            "radar_diagnostics": (persisted.get("source_meta") or {}).get(
                "radar_diagnostics", {}),
        }
        print("⚡ %s 改讀 Supabase 完整快照（來源日 %s），共 %s 檔" %
              (mode, persisted.get("source_date") or "未標日期",
               len(persisted["rows"])))
        return persisted["rows"], persisted["skipped"], persisted["momentum"]

    # 快取失效時只允許一個 worker 進行全量選股；其他請求等候後重新命中快取，
    # 避免朋友同時開啟選股台時重複打 Yahoo／資料庫並放大延遲。
    with _screener_compute_lock:
        now = time.time()
        hit = _screener_cache.get(mode)
        if hit and not force_refresh and now - hit["at"] < cache_ttl:
            return hit["rows"], hit["skipped"], hit["momentum"]

        # 另一個請求可能在等待鎖期間剛好保存了持久化快照，再檢查一次。
        persisted = (_load_persisted_screener_snapshot(mode)
                     if can_use_persisted else None)
        if persisted is not None and _screener_snapshot_valid_for_today(persisted):
            _screener_cache[mode] = {
                "at": now, "rows": persisted["rows"],
                "skipped": persisted["skipped"], "momentum": persisted["momentum"],
                "source_date": persisted.get("source_date"),
                "radar_diagnostics": (persisted.get("source_meta") or {}).get(
                    "radar_diagnostics", {}),
            }
            print("⚡ %s 鎖內改讀 Supabase 完整快照（來源日 %s），共 %s 檔" %
                  (mode, persisted.get("source_date") or "未標日期",
                   len(persisted["rows"])))
            return persisted["rows"], persisted["skipped"], persisted["momentum"]

        inst = fetch_institutional_data() or {} if inst is None else inst
        ind_map = get_industry_map() or {} if ind_map is None else ind_map
        market_map = get_market_map() or {}
        radar_universe_count = 0
        radar_diagnostics = {
            "universe_count": 0,
            "institution_buy_count": 0,
            "quote_missing_count": 0,
            "spark_pct_missing_count": 0,
            "spark_pct_below_threshold_count": 0,
            "spark_qualified_count": 0,
            "deep_candidate_count": 0,
            "price_missing_count": 0,
            "daily_limit_rejected_count": 0,
            "liquidity_rejected_count": 0,
            "final_count": 0,
        }
        if mode == "radar":
            # 實驗版多訊號候選池：不再先用「法人買超 > 0」及「當日漲幅 >= 1.5%」雙重門檻排除股票。
            # 原版會天然偏向「今天已經大漲、且法人也買」的樣本，深度技術分析反而變成事後確認。
            # 這次只改候選池，不改評分權重與技術指標分數。
            revenue = {} if revenue is None else revenue
            valuation = {} if valuation is None else valuation
            momentum = {}
            universe_codes = _radar_equity_universe(ind_map, inst)
            radar_universe_count = len(universe_codes)
            radar_diagnostics["universe_count"] = radar_universe_count
            # 即時初篩只需最新價與前一收盤；取 5 日即可，避免為全市場
            # 數千檔下載三個月歷史序列（此處不會使用歷史收盤序列）。
            spark_quotes = _fetch_yahoo_spark_bulk(
                universe_codes, rng="5d", force_refresh=force_refresh,
                market_map=market_map, include_history=False)
            candidates = []
            for code in universe_codes:
                quote = spark_quotes.get(code) or {}
                if not quote:
                    radar_diagnostics["quote_missing_count"] += 1
                    continue
                pct = quote.get("pct")
                if pct is None:
                    radar_diagnostics["spark_pct_missing_count"] += 1
                    continue
                pct = float(pct)
                investor = inst.get(code) or {}
                raw_lots = investor.get("total_net_lots")
                try:
                    total_lots = int(float(raw_lots or 0))
                except Exception:
                    total_lots = 0
                turnover = calc_turnover_billion(quote.get("close"), quote.get("volume"))
                candidates.append((code, {
                    "name": investor.get("name") or stock_display_name(code, inst_data=inst, fallback=code),
                    "total_net_lots": total_lots,
                    "cum_lots": total_lots, "buy_days": 1,
                    "spark_pct": pct, "spark_turnover": turnover,
                }))
            radar_diagnostics["spark_qualified_count"] = len(candidates)
            radar_diagnostics["institution_buy_count"] = sum(
                1 for _c, info in candidates if info.get("total_net_lots", 0) > 0)
            radar_diagnostics["spark_pct_below_threshold_count"] = sum(
                1 for _c, info in candidates if info.get("spark_pct", 0) < 1.5)
            deep_limit = (int(radar_deep_limit) if radar_deep_limit else RADAR_DEEP_SCAN_LIMIT)
            deep_limit = max(4, min(deep_limit, RADAR_DEEP_SCAN_LIMIT))
            by_code = {c: info for c, info in candidates}
            # Price/turnover/category coverage choose research slots; institution
            # buying is an annotation and cannot buy a deep-analysis slot.
            from selection_logic import radar_candidates
            pool = radar_candidates(candidates, deep_limit,
                {c: stock_category(c, ind_map) for c, _ in candidates})
            radar_diagnostics["deep_candidate_count"] = len(pool)
            radar_diagnostics["deep_candidate_limit"] = deep_limit
            radar_diagnostics["scan_policy_version"] = RADAR_SCAN_POLICY_VERSION
            if pool:
                try:
                    cum_map = {c: (cl, bd) for c, _nm, cl, bd in get_cumulative_net_buy(
                        days=10, top_n=len(pool) * 3, codes=[c for c, _ in pool])}
                    for code, info in pool:
                        cl, bd = cum_map.get(code, (None, None))
                        if cl is not None:
                            info["cum_lots"] = int(cl)
                        if bd is not None:
                            info["buy_days"] = int(bd)
                except Exception as exc:
                    print(f"⚠️ 補查近十日買超天數失敗: {exc}")
                    for _code, info in pool:
                        info["buy_days"] = None
        else:
            revenue = fetch_monthly_revenue() or {} if revenue is None else revenue
            valuation = fetch_valuation() or {} if valuation is None else valuation
            momentum = get_industry_momentum(revenue, ind_map)
            # 候選池＝三類各自取前 N 名後合併成一份排行。
            # 不用單一全市場排行：電子股的買超量級遠大於傳產與金融，
            # 混在一起排名時非電子類會被整批擠掉；
            # 但也不該讓使用者自己切類別，切到空頁面同樣沒有意義。
            # 各類取完再合併，既保證每類都有代表，又只需要看一份清單。
            quota = {"電子": 90, "傳產": 60, "金融": 30}
            pool = []
            for cat, n_take in quota.items():
                cat_codes = [c for c in ind_map if stock_category(c, ind_map) == cat]
                if not cat_codes:
                    continue
                for c, nm, cl, bd in get_cumulative_net_buy(
                        days=10, top_n=n_take, codes=cat_codes):
                    pool.append((c, {
                        "name": nm,
                        "total_net_lots": inst.get(c, {}).get("total_net_lots", 0),
                        "cum_lots": cl, "buy_days": bd}))

        streaks = get_consecutive_days_batch([c for c, _ in pool])

        # 流動性門檻依「個股所屬類別」判斷：
        # 傳產與金融的成交金額天生低於電子股，用同一組門檻會整批被濾掉。
        LIQUIDITY = {"電子": (10, 1.0), "傳產": (8, 0.3), "金融": (8, 0.3)}

        from screener_freshness import quote_date as observed_quote_date
        rows, skipped_liquidity = [], 0
        quote_failures = 0
        # 選股台的候選池動輒上百檔，序列請求是這一頁最大的延遲來源。
        # 這裡開比較多執行緒——一次把整池抓完，總時間才不會隨檔數線性增加。
        default_price_workers = 4 if mode == "radar" else 16
        effective_price_workers = max(1, int(price_workers or default_price_workers))
        for code, info, price in _iter_screener_pool_prices(
                pool, mode, effective_price_workers, market_map, force_refresh):
            if not price:
                quote_failures += 1
                if mode == "radar":
                    radar_diagnostics["price_missing_count"] += 1
                continue
            if abs(price["pct"]) > 10.5:
                if mode == "radar":
                    radar_diagnostics["daily_limit_rejected_count"] += 1
                continue
            min_close, min_turnover = LIQUIDITY.get(
                stock_category(code, ind_map), (8, 0.3))
            if price["close"] < min_close:
                skipped_liquidity += 1
                if mode == "radar":
                    radar_diagnostics["liquidity_rejected_count"] += 1
                continue
            turnover = calc_turnover_billion(price["close"], price["volume"])
            if turnover < min_turnover:
                skipped_liquidity += 1
                if mode == "radar":
                    radar_diagnostics["liquidity_rejected_count"] += 1
                continue
            # 不再用「當日漲幅至少 1.5%」硬切候選股；由突破、量能、位置與過熱扣分排序。

            revenue_snapshot = revenue.get(code) or {}
            cum_yoy = revenue_snapshot.get("cum_yoy_pct")
            streak = streaks.get(code, 0)
            ind_code = ind_map.get(code)
            ind_txt = industry_name(ind_code) if ind_code else "未分類"
            industry_stats = momentum.get(ind_code) if ind_code else None
            if mode == "radar" and ind_code:
                # 雷達只需確認產業對照存在，不必為完整度再抓產業動能統計。
                industry_stats = {"industry_code": ind_code}

            sc = score_stock_by_category(
                code, ind_map, price, cum_yoy, valuation.get(code, {}),
                streak, info["cum_lots"], turnover, momentum)
            pe, pb, dy = sc["pe"], sc["pb"], sc["yield"]
            peg = sc.get("peg")
            total = sc["total"]
            rev_score = sc.get("rev", 0); val_score = sc.get("val", 0)
            mom_score = sc.get("mom", 0); streak_score = sc.get("streak_score", 0)
            chip_tech = sc.get("chip", 0); caps = sc.get("caps", ("", "", "", "", ""))

            radar_score = score_radar_breakout(price) if mode == "radar" else None
            if radar_score:
                total = radar_score["total"]

            breakout = ""
            if price.get("high_60d") and price["close"] >= price["high_60d"]:
                breakout = "季線新高"
            elif price.get("high_20d") and price["close"] >= price["high_20d"]:
                breakout = "破月高"

            rows.append({
                "code": code, "name": info["name"], "industry": ind_txt,
                "close": price["close"], "pct": price["pct"], "score": total,
                "quote_date": observed_quote_date(price),
                "rev": rev_score, "val": val_score, "mom": mom_score,
                "streak": streak, "streak_score": streak_score, "chip": chip_tech,
                "cum_yoy": cum_yoy, "revenue_yoy": revenue_snapshot.get("yoy_pct"),
                "revenue_period": revenue_snapshot.get("period"),
                "pe": pe, "pb": pb, "yield": dy,
                "peg": peg, "turnover": turnover, "caps": caps,
                "category": sc["category"],
                "cum_lots": info["cum_lots"], "buy_days": info["buy_days"],
                "breakout": breakout, "vol_ratio": price.get("vol_ratio"),
                "radar_score_detail": radar_score if mode == "radar" else None,
                "radar_penalty": radar_score.get("penalty", 0) if mode == "radar" and radar_score else 0,
                "radar_penalty_reason": radar_score.get("penalty_reason", "") if mode == "radar" and radar_score else "",
                "breakout_type": radar_score.get("breakout_type", "") if mode == "radar" and radar_score else "",
                # 20 日／60 日均線交叉。只標示不加分——
                # 交接文件明訂不可因畫面需求自行改分數或排序，
                # 所以雷達的篩選與名次完全不受影響，這只是多一個看得到的事實。
                "ma_cross": golden_cross_state(price),
                # MACD 交叉。同樣只標示不加分——
                # 單看 MACD 在強勢股上太常見，跟 20/60 均線一起看才有分量。
                "macd_cross": macd_cross_state(price),
                "pos": price.get("pos_vs_60d_high"),
                "ma20": price.get("ma20"),
                "ma60": price.get("ma60"),
                "volume_shares": price.get("volume"),
                "up_streak": price.get("up_streak", 0),
                "data_quality": build_screener_data_quality(
                    cum_yoy, valuation.get(code, {}), industry_stats,
                    info.get("cum_lots"), price, mode=mode),
                "radar_state": classify_radar_state(price),
            })

        if pool and quote_failures == len(pool):
            raise RuntimeError("候選行情全部讀取失敗，保留原快照")
        source_date = _screener_source_date()
        # 關鍵修正：法人來源日可能在週末／來源暫缺時為 None。
        # 舊版記憶體快取沒有 computed_at，_screener_snapshot_is_recent() 因而
        # 把剛算完的 rows 當成過期資料，工作台每次輪詢都看不到剛完成的結果。
        # computed_at 只表示計算完成時間，不冒充行情來源日；UI 仍保留「未標日期」。
        computed_at = taiwan_now().isoformat()
        cache_item = {"at": now, "rows": rows,
                      "skipped": skipped_liquidity, "momentum": momentum,
                      "source_date": source_date,
                      "computed_at": computed_at}
        if mode == "blackhorse":
            days=[r.get("quote_date") for r in rows]
            cache_item["source_meta"] = {"blackhorse_policy": 1,
                "quote_date": max(d for d in days if d) if any(days) else None,
                "quote_date_min": min(d for d in days if d) if any(days) else None,
                "unknown_quote_count": sum(not d for d in days),
                "quote_date_max": max(d for d in days if d) if any(days) else None,
                "price_missing_count": quote_failures, "deep_candidate_count": len(pool)}
        if mode == "radar":
            radar_diagnostics["final_count"] = len(rows)
            cache_item["scan_universe_count"] = radar_universe_count
            cache_item["scan_finished_at"] = taiwan_now().isoformat()
            cache_item["radar_diagnostics"] = radar_diagnostics
        if persist or (mode == "radar" and persist_live):
            persisted_meta = dict(cache_item.get("source_meta") or {})
            persisted_mode = mode
            if mode == "radar":
                persisted_meta["radar_diagnostics"] = radar_diagnostics
                persisted_meta["scan_universe_count"] = radar_universe_count
                persisted_meta["scan_finished_at"] = cache_item.get("scan_finished_at")
                if persist_live and not persist:
                    persisted_mode = "radar_live"
            prior_live = None
            if persisted_mode == "radar_live":
                try:
                    prior_live = _load_recent_live_radar_snapshot(max_age_seconds=1800)
                except Exception as exc:
                    print(f"雷達通知基準讀取失敗：{type(exc).__name__}", flush=True)
            saved = _save_persisted_screener_snapshot(
                persisted_mode, rows, skipped_liquidity, momentum,
                source_date=source_date, source_meta=persisted_meta,
            )
            if saved is False:
                raise RuntimeError("選股快照未確認保存，請稍後重試")
            if prior_live and prior_live.get("rows"):
                try:
                    _archive_live_radar_changes(prior_live, rows)
                except Exception as exc:
                    print(f"雷達通知保存失敗：{type(exc).__name__}", flush=True)
        _screener_cache[mode] = cache_item
        return rows, skipped_liquidity, momentum

_SCREENER_REFRESH_LOCK = threading.Lock()


def _archive_live_radar_changes(previous, rows):
    from notification_center import RADAR_PREFIX, radar_event_identity, save_events
    from screener_freshness import date_text
    now = taiwan_now()
    before = previous.get("computed_at")
    if not before or not _is_taiwan_intraday_window(now):
        return
    local_before = before.replace(tzinfo=timezone.utc) if before.tzinfo is None else before
    if local_before.astimezone(now.tzinfo).date() != now.date():
        return
    day = now.date().isoformat()
    previous_rows = previous["rows"][:50]
    prior_dated = {str(row.get("code") or "").strip() for row in previous_rows
                   if date_text(row.get("quote_date")) == day}
    old = _normalise_pick_rows(previous_rows, "radar")
    new = _normalise_pick_rows([row for row in rows[:50]
                               if date_text(row.get("quote_date")) == day], "radar")
    if not old or not new:
        return
    by_code = {row["code"]: row["notice_stock"] for row in new}
    stamp = now.isoformat()
    events = {}
    for item in _radar_events(new, old):
        evidence = {key: value for key, value in item["evidence"].items() if key != "stocks"}
        codes = evidence.get("codes") or [evidence.get("code")]
        stocks = [by_code[code] for code in codes if code in by_code]
        if item["event_key"] == "radar_entered":
            detail = "相較上一批盤中雷達資料新增。"
        else:
            if evidence.get("code") not in prior_dated:
                continue
            detail = f'上一批 {evidence.get("old") or "無型態"} → 本批 {evidence.get("new") or "無型態"}'
        events[radar_event_identity(item)] = dict(
            title=item["title"], detail=detail, observed_at=stamp,
            evidence=evidence, event_key=item["event_key"], stocks=stocks)
    save_events(lambda: _taiex_reduction_connect(connect_timeout=4), RADAR_PREFIX, now.date(), events)

_SCREENER_REFRESH_RUNNING = {"blackhorse": False, "radar": False}

_SCREENER_REFRESH_ERRORS = {}

SCREENER_STALE_SNAPSHOT_MAX_AGE_SECONDS = 3 * 86400


def _screener_snapshot_is_recent(snapshot, max_days=3):
    """檢查快照是否可作為明示來源日期的暫時畫面。

    休市日若資料供應端沒有回傳 source_date，不能因此直接丟棄一份
    剛完成、且有實際股票列的快照；可用 computed_at 回推快照建立日期。
    UI 必須顯示該日期，絕不把舊資料標成今日即時資料。
    """
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("rows"), list):
        return False
    source_date = snapshot.get("source_date")
    if isinstance(source_date, datetime):
        source_date = source_date.date()
    if isinstance(source_date, str):
        try:
            source_date = date.fromisoformat(source_date[:10])
        except ValueError:
            source_date = None
    if not isinstance(source_date, date):
        computed_at = snapshot.get("computed_at") or snapshot.get("scan_finished_at")
        try:
            if isinstance(computed_at, str):
                computed_at = datetime.fromisoformat(computed_at.replace("Z", "+00:00"))
            if isinstance(computed_at, datetime):
                if computed_at.tzinfo is None:
                    computed_at = computed_at.replace(tzinfo=timezone.utc)
                source_date = computed_at.astimezone(TW_TZ).date()
        except (TypeError, ValueError, OverflowError):
            source_date = None
    if not isinstance(source_date, date):
        return False
    today = taiwan_today()
    return source_date <= today and (today - source_date).days <= int(max_days)


def _screener_recent_snapshot(mode):
    """優先取 process 記憶體，再取共享快照；休市日按交易日曆允許保留最近 7 日資料。"""
    mode = str(mode or "").strip()
    # 休市日可能連續數個日曆日沒有新報價（例如週末接國定假日）；
    # 仍可顯示最後有效快照，但 UI 必須保留來源日期，不冒充今日即時資料。
    # 休市日直接沿用最近一份有效收盤快照；資料來源日期可能因上游缺欄位
    # 而為空，此時 _screener_snapshot_is_recent 會使用 computed_at 判斷新鮮度。
    max_days = 3 if (is_twse_trading_day(taiwan_today()) and _is_taiwan_intraday_window()) else 7
    cached = _screener_cache.get(mode)
    cached_rows = cached.get("rows") if isinstance(cached, dict) else None
    cached_usable = bool(cached and isinstance(cached_rows, list)
                         and (cached_rows or _screener_empty_result_has_scan_evidence(mode, cached)))
    if mode == "radar" and not _radar_snapshot_matches_policy(cached):
        cached_usable = False
    if (cached_usable and _screener_snapshot_is_recent(cached, max_days) and
            _radar_live_cache_is_fresh(cached)):
        return cached, "記憶體資料"
    persisted = _load_persisted_screener_snapshot(mode)
    if persisted and _screener_snapshot_is_recent(persisted, max_days):
        # 來源日未確認時，保留 None；computed_at 只用來判斷快照保存多久，
        # 不可把計算日顯示成行情來源日。
        persisted_source_date = persisted.get("source_date")
        _screener_cache[mode] = {
            "at": time.time(), "rows": persisted["rows"],
            "skipped": persisted.get("skipped", 0),
            "momentum": persisted.get("momentum", {}),
            "source_date": persisted_source_date,
            "computed_at": persisted.get("computed_at"),
            "source_meta": persisted.get("source_meta") or {},
            "scan_finished_at": (persisted.get("source_meta") or {}).get("scan_finished_at"),
            "radar_diagnostics": (persisted.get("source_meta") or {}).get("radar_diagnostics", {}),
        }
        return _screener_cache[mode], "共享資料"
    return None, "尚未建立可用資料"


def _screener_refresh_status(mode, started=False):
    with _SCREENER_REFRESH_LOCK:
        running = bool(_SCREENER_REFRESH_RUNNING.get(mode))
        failure = _SCREENER_REFRESH_ERRORS.get(mode)
    building = bool(started or running)
    note = ("已排入背景候選掃描；完成後自動更新。" if started else
            "背景候選掃描已排程或執行中；完成後自動更新。" if running else
            "最近一次候選掃描失敗；請稍後按重新整理重試。" if failure else
            "資料稍後更新，請晚點再按重新整理。")
    return {"building":building, "deferred":not building, "note":note}


def _start_screener_background_refresh(mode, intraday=False,
                                      radar_deep_limit=None, on_complete=None,
                                      on_failure=None, price_workers=None):
    """每個 process 每個模式只允許一個全量刷新，盤中結果不覆蓋收盤快照。

    `on_complete` 僅在計算成功後執行，供 LINE 在 webhook 已立即回覆後
    推送完成的真實結果；回呼失敗不能影響快照寫入或背景 worker 收尾。
    """
    mode = str(mode or "").strip()
    if mode not in ("blackhorse", "radar"):
        return False
    # Scan work is optional; never let a cold-start/manual refresh evict the web
    # process while it is serving positions, trades, or other pages. A later
    # request/poll can start it when the existing snapshot is no longer busy.
    # Use the original candidate coverage on weekdays and weekends alike.
    # Radar history requests are bounded in batches, not by shrinking the universe.
    if mode == "radar":
        requested_limit = RADAR_SCHEDULED_DEEP_SCAN_LIMIT if radar_deep_limit is None else int(radar_deep_limit)
        radar_deep_limit = max(4, min(requested_limit, RADAR_DEEP_SCAN_LIMIT))
    light_radar = mode == "radar"
    reserve_mb = RADAR_LIGHT_SCAN_RESERVE_MB
    with _SCREENER_REFRESH_LOCK:
        failure = _SCREENER_REFRESH_ERRORS.get(mode)
        if failure and time.monotonic() - failure < 60:
            return False
    if not _background_work_memory_safe(reserve_mb=reserve_mb, label=f"選股刷新 {mode}"):
        print("⚠️ 選股背景刷新延後 %s：保留持股與一般網頁請求的記憶體" % mode,
              flush=True)
        return False
    with _SCREENER_REFRESH_LOCK:
        if _SCREENER_REFRESH_RUNNING.get(mode):
            return False
        _SCREENER_REFRESH_RUNNING[mode] = True
        _SCREENER_REFRESH_ERRORS.pop(mode, None)

    def worker():
        completed = False
        failure = None
        try:
            # Recheck after queueing: another completed job may have consumed RAM.
            if not _background_work_memory_safe(reserve_mb=reserve_mb, label=f"選股刷新 {mode}"):
                raise RuntimeError("背景掃描暫緩：可用記憶體不足")
            kwargs = {"persist": not intraday, "force_refresh": True,
                      "persist_live": bool(intraday and mode == "radar")}
            if radar_deep_limit is not None and mode == "radar":
                kwargs["radar_deep_limit"] = radar_deep_limit
            # Background scans share the single web process with portfolio writes.
            # Limit quote fan-out for both modes; synchronous/manual calculations
            # keep their existing worker count and ranking logic.
            kwargs["price_workers"] = (min(2, max(1, int(price_workers or 2))) if light_radar
                                       else min(2, max(1, int(price_workers or 2))))
            compute_screener_rows(mode, **kwargs)
            if mode == "radar":
                snapshot = _screener_cache.get(mode)
                if (not isinstance(snapshot, dict) or
                        not isinstance(snapshot.get("rows"), list) or
                        (not snapshot["rows"] and not _screener_empty_result_has_scan_evidence(mode, snapshot))):
                    raise RuntimeError("行情資料不足，尚未建立可信雷達快照")
            completed = True
            print("✅ 選股背景刷新完成 %s%s" %
                  (mode, "（盤中不寫入收盤快照）" if intraday else ""))
        except Exception as exc:
            failure = exc
            print("⚠️ 選股背景刷新失敗 %s: %s" % (mode, exc))
        finally:
            with _SCREENER_REFRESH_LOCK:
                _SCREENER_REFRESH_RUNNING[mode] = False
                if failure is not None:
                    _SCREENER_REFRESH_ERRORS[mode] = time.monotonic()
            if completed and callable(on_complete):
                try:
                    on_complete()
                except Exception as exc:
                    print("⚠️ 選股背景完成回呼失敗 %s: %s" % (mode, exc))
            elif failure is not None and callable(on_failure):
                try:
                    on_failure(failure)
                except Exception as exc:
                    print("⚠️ 選股背景失敗回呼失敗 %s: %s" % (mode, exc))

    # Keep manual/automatic screener refreshes in the same single-worker queue as
    # warm-up and daily snapshots; otherwise they can still overlap those jobs.
    try:
        _BACKGROUND_JOB_EXECUTOR.submit(worker)
    except Exception as exc:
        with _SCREENER_REFRESH_LOCK:
            _SCREENER_REFRESH_RUNNING[mode] = False
        print("⚠️ 選股背景刷新無法排入序列佇列 %s: %s" %
              (mode, type(exc).__name__), flush=True)
        return False
    return True


def _blackhorse_snapshot_due(snapshot):
    from screener_freshness import blackhorse_due
    return blackhorse_due(snapshot, taiwan_now(), _is_taiwan_intraday_window(),
                          is_twse_trading_day, _screener_source_date())


def _blackhorse_intraday_refresh_due():
    try:
        return _blackhorse_snapshot_due(_load_persisted_screener_snapshot("blackhorse"))
    except Exception as exc:
        print("⚠️ 黑馬更新狀態暫缺：%s" % type(exc).__name__, flush=True)
        return False,None


def _maybe_start_scheduled_blackhorse_refresh():
    due, age = _blackhorse_intraday_refresh_due()
    if not due:return False
    return _start_screener_background_refresh("blackhorse", intraday=False, price_workers=2)


def _do_scheduled_radar_live_snapshot():
    """排程用盤中雷達 producer；結果只寫 radar_live，不覆蓋收盤 radar。"""
    if not _is_taiwan_intraday_window():
        return "目前非台股一般盤中時段，未抓取盤中雷達資料"
    with _SCREENER_REFRESH_LOCK:
        if _SCREENER_REFRESH_RUNNING.get("radar"):
            return "已有雷達背景掃描正在執行，本次略過"
        _SCREENER_REFRESH_RUNNING["radar"] = True
    try:
        rows, skipped, _momentum = compute_screener_rows(
            "radar", persist=False, force_refresh=True,
            radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT, persist_live=True,
            price_workers=2)
        result = (f"已完成盤中雷達資料：掃描 {len(rows) + int(skipped or 0)} 檔候選、"
                  f"輸出 {len(rows)} 檔；有效期 {RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS // 60} 分鐘")
        # Short-term has its own staggered authenticated schedule. Radar failures
        # must not gate it, and successful Radar jobs must not double-trigger it.
        # Keep the 10-minute Radar producer isolated from Blackhorse. The next
        # idle cron tick may refresh Blackhorse if RSS has returned to a safe level.
        return result
    finally:
        with _SCREENER_REFRESH_LOCK:
            _SCREENER_REFRESH_RUNNING["radar"] = False


def build_screener_data_quality(cum_yoy, valuation, industry_stats,
                                 cum_lots, price, mode=None):
    """只用現有資料標示選股資料完整度，不用缺資料猜測分數。"""
    if mode == "radar":
        checks = [
            ("行情", bool(price and price.get("close") is not None)),
            ("量能", bool(price and price.get("vol_ratio") is not None)),
            ("位階", bool(price and any(price.get(k) is not None
                                        for k in ("high_20d", "high_60d", "ma20")))),
            ("法人", cum_lots is not None),
            ("產業", industry_stats is not None),
        ]
    else:
        checks = [
            ("營收", cum_yoy is not None),
            ("估值", any((valuation or {}).get(k) is not None
                          for k in ("pe", "pb", "yield"))),
            ("產業", industry_stats is not None),
            ("法人", cum_lots is not None),
            ("行情", bool(price and price.get("close") is not None)),
        ]
    missing = [label for label, ok in checks if not ok]
    valid = sum(1 for _, ok in checks if ok)
    return {
        "valid": valid,
        "total": len(checks),
        "missing": missing,
        "complete": valid == len(checks),
    }


def score_radar_breakout(price, market_pct=None):
    """雷達專用 100 分制：突破品質 30、趨勢 25、量能 20、進場位置 15、相對強度 10。
    過度乖離會扣分；權重屬待歷史回測驗證的研究版，非已證實最佳值。
    """
    price = price or {}
    close = price.get("close")
    ma20, ma20_prev = price.get("ma20"), price.get("ma20_prev")
    ma60, ma60_prev = price.get("ma60"), price.get("ma60_prev")
    high20, high60 = price.get("high_20d"), price.get("high_60d")
    vol_ratio = float(price.get("vol_ratio") or 0)
    pct = float(price.get("pct") or 0)

    def pct_diff(a, b):
        try:
            return (float(a) - float(b)) / float(b) * 100 if a is not None and b not in (None, 0) else None
        except (TypeError, ValueError, ZeroDivisionError):
            return None

    dist20 = pct_diff(close, ma20)
    is_60d = bool(high60 and close is not None and close >= high60)
    is_20d = bool(high20 and close is not None and close >= high20)
    breakout_score = 30 if is_60d else (23 if is_20d else 0)
    if not is_60d and not is_20d and ma20 and close is not None and close >= ma20:
        breakout_score = 6  # 站上均線不等於真正突破

    trend_score = 0
    if ma20 and close is not None and close >= ma20: trend_score += 10
    if ma20 and ma20_prev and ma20 > ma20_prev: trend_score += 8
    if ma60 and close is not None and close >= ma60: trend_score += 4
    if ma60 and ma60_prev and ma60 > ma60_prev: trend_score += 3

    if vol_ratio >= 2.0: volume_score = 20
    elif vol_ratio >= 1.5: volume_score = 16
    elif vol_ratio >= 1.2: volume_score = 11
    elif vol_ratio >= 1.0: volume_score = 6
    else: volume_score = 0

    if dist20 is None: entry_score = 5
    elif 0 <= dist20 <= 5: entry_score = 15
    elif 5 < dist20 <= 8: entry_score = 11
    elif 8 < dist20 <= 12: entry_score = 7
    elif -3 <= dist20 < 0: entry_score = 6
    else: entry_score = 2

    rel = None
    try:
        if market_pct is not None: rel = pct - float(market_pct)
    except (TypeError, ValueError):
        rel = None
    if rel is None:
        rel_score = 7 if pct >= 0 else (4 if pct > -2 else 1)
    else:
        rel_score = 10 if rel >= 2 else (8 if rel >= 1 else (6 if rel >= 0 else (3 if rel > -2 else 0)))

    raw_score = breakout_score + trend_score + volume_score + entry_score + rel_score
    penalty, reasons = 0, []
    if dist20 is not None:
        if dist20 > 20: penalty += 15; reasons.append("距20日均線超過20%")
        elif dist20 > 15: penalty += 10; reasons.append("距20日均線超過15%")
        elif dist20 > 10: penalty += 5; reasons.append("距20日均線超過10%")
    # 不因單日漲幅直接扣分；追高風險改看月線／季線乖離。
    dist60 = pct_diff(close, ma60)
    if dist60 is not None:
        if dist60 > 30: penalty += 5; reasons.append("距季線超過30%")
        elif dist60 > 20: penalty += 3; reasons.append("距季線超過20%")
    penalty = min(20, penalty)
    total = max(0, min(100, raw_score - penalty))
    return {"total": total, "breakout_score": breakout_score, "trend_score": trend_score,
            "volume_score": volume_score, "entry_score": entry_score, "relative_score": rel_score,
            "penalty": penalty, "penalty_reason": "、".join(reasons) if reasons else "無過熱扣分",
            "dist20_pct": round(dist20, 2) if dist20 is not None else None,
            "breakout_type": "60日新高" if is_60d else ("20日新高" if is_20d else "未確認突破")}


def classify_radar_state(price):
    """Classify price direction and volume without inventing bullish evidence."""
    from selection_logic import radar_state
    return radar_state(price)
