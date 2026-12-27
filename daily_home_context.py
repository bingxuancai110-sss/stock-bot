"""今日頁共用資料：盤前變化、快照、美股。"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from db_core import get_db_connection, release_db_connection
from institutional_flows import fetch_institutional_data
from market_index import fetch_taiex_summary
from monthly_revenue import fetch_monthly_revenue
from shared_snapshots import _load_shared_data_snapshots_bulk
from stock_quotes import get_industry_map
from stock_valuation import fetch_valuation
from tw_calendar import taiwan_today


# V262: separate official live quotes from slow-moving history, avoid MIS round-trips while
# refreshing 3mo history, use known exchange suffixes, and stale-while-revalidate the TAIEX
# index on page render so an upstream timeout cannot hold the whole page for six seconds.
# Portfolio totals still use an actual valid price series; new symbols with no usable quote are
# not assigned fabricated prices.

# 首頁短 TTL 快取：避免使用者在首頁／持股／首頁間快速切換時，
# 每次都重新查相同的共享快照與操作日誌。這些資料本身就不是毫秒級變動；
# 即時股價仍每次重新抓，不經這個快取。
_HOMEPAGE_SHARED_CACHE = {"key": None, "ts": 0.0, "value": None}

_HOMEPAGE_SHARED_CACHE_BY_KEY = {}  # V256: keep one entry per user/holdings signature; do not let users evict each other.

_HOMEPAGE_CACHE_LOCK = threading.RLock()

_HOMEPAGE_SHARED_REFRESH_LOCK = threading.Lock()

_HOMEPAGE_SHARED_REFRESHING = set()


def _refresh_homepage_shared_data(shared_key, user_id, position_codes):
    """在回應送出後背景刷新首頁共享資料；舊資料先供頁面使用，不阻塞導覽。"""
    with _HOMEPAGE_SHARED_REFRESH_LOCK:
        if shared_key in _HOMEPAGE_SHARED_REFRESHING:
            return False
        _HOMEPAGE_SHARED_REFRESHING.add(shared_key)

    started = time.monotonic()
    try:
        def load_revenue_valuation_industry_bundle():
            _load_shared_data_snapshots_bulk(("monthly_revenue", "valuation", "stock_info_map"))
            return (fetch_monthly_revenue(homepage=True), fetch_valuation(), get_industry_map())
        loaders = [
            ("法人", lambda: fetch_institutional_data(position_codes)),
            ("今日事件", lambda: _get_daily_home_context(user_id, taiwan_today(), position_codes)),
            ("營收／估值／產業", load_revenue_valuation_industry_bundle),
            ("大盤", fetch_taiex_summary),
        ]
        def load(item):
            label, loader = item
            t0 = time.monotonic()
            try:
                value = loader()
                print("⏱️ 首頁背景刷新：%s %.0fms" % (label, (time.monotonic()-t0)*1000), flush=True)
                return value
            except Exception as exc:
                print("⚠️ 首頁背景刷新失敗 %s（%.0fms）：%s" % (label, (time.monotonic()-t0)*1000, exc), flush=True)
                return None

        # 背景工作限為 2 個 worker，避免跟前景持股／走勢查詢搶完 DB pool。
        with ThreadPoolExecutor(max_workers=2) as executor:
            raw_refreshed = list(executor.map(load, loaders))
        core_bundle = raw_refreshed[2] if len(raw_refreshed) > 2 else None
        if not isinstance(core_bundle, (list, tuple)) or len(core_bundle) != 3:
            core_bundle = ({}, {}, {})
        refreshed = [raw_refreshed[0], raw_refreshed[1],
                     core_bundle[0] or {}, core_bundle[1] or {},
                     core_bundle[2] or {}, raw_refreshed[3] if len(raw_refreshed) > 3 else {}]

        with _HOMEPAGE_CACHE_LOCK:
            _shared_entry = _HOMEPAGE_SHARED_CACHE_BY_KEY.get(shared_key)
            current = (_shared_entry.get("value") if _shared_entry else
                       (_HOMEPAGE_SHARED_CACHE.get("value") if _HOMEPAGE_SHARED_CACHE.get("key") == shared_key else None))
            previous = list(current) if isinstance(current, (list, tuple)) else None
            if previous and len(previous) == len(refreshed):
                for index, value in enumerate(refreshed):
                    # 失敗／空回應時保留最後一份有效資料，避免一次上游或 DB 抖動把畫面洗成空白。
                    if value is None or (not value and previous[index]):
                        refreshed[index] = previous[index]
            refreshed = [({} if value is None else value) for value in refreshed]
            _refresh_ts = time.monotonic()
            _entry = _HOMEPAGE_SHARED_CACHE_BY_KEY.get(shared_key)
            if _entry is not None:
                _entry.update({"ts": _refresh_ts, "value": refreshed})
            if _HOMEPAGE_SHARED_CACHE.get("key") == shared_key:
                _HOMEPAGE_SHARED_CACHE.update({"ts": _refresh_ts, "value": refreshed})
        print("⚡ 首頁共享資料背景刷新完成 %.0fms" % ((time.monotonic()-started)*1000), flush=True)
        return True
    finally:
        with _HOMEPAGE_SHARED_REFRESH_LOCK:
            _HOMEPAGE_SHARED_REFRESHING.discard(shared_key)


def _schedule_homepage_shared_data_refresh(shared_key, user_id, position_codes):
    """排程背景刷新；只在頁面內容已生成後呼叫。"""
    try:
        thread = threading.Thread(
            target=_refresh_homepage_shared_data,
            args=(shared_key, str(user_id), list(position_codes or [])),
            name="homepage-shared-refresh", daemon=True)
        thread.start()
        return True
    except Exception as exc:
        print("⚠️ 排程首頁共享資料刷新失敗：%s" % exc, flush=True)
        return False


def _premarket_json_value(value, expected):
    """把 JSONB／舊部署可能回傳的 JSON 字串轉成安全容器；不猜測缺失資料。"""
    parsed = value
    if isinstance(parsed, str):
        try:
            parsed = json.loads(parsed)
        except (TypeError, ValueError, json.JSONDecodeError):
            parsed = None
    if expected == "list":
        return list(parsed) if isinstance(parsed, (list, tuple)) else []
    if expected == "dict":
        return dict(parsed) if isinstance(parsed, dict) else {}
    return parsed


def _premarket_record_list(value):
    """只保留盤前清單中的 dict 記錄，丟棄無法安全渲染的舊 scalar。"""
    return [item for item in _premarket_json_value(value, "list")
            if isinstance(item, dict)]


def _premarket_record_map(value):
    """只保留法人 map 中 value 為 dict 的記錄，避免舊資料污染整頁渲染。"""
    parsed = _premarket_json_value(value, "dict")
    return {str(code): item for code, item in parsed.items()
            if isinstance(item, dict)}


def _change_event_identity(event):
    """事件去重鍵；優先使用寫入時的 event_key，避免全域與個人列重複。"""
    if not isinstance(event, dict):
        return ""
    return str(event.get("event_key") or (
        f"{event.get('category', '')}:{event.get('title', '')}"
    )).strip()

# 今日首頁的 fast fragment 與完整 fragment 會在數秒內連續到達；
# 將同一位使用者、同一顯示日的快照與事件時間線短暫共用，
# 避免兩次 fragment 重複查詢資料庫。這不是行情快取，也不改資料日期。
_DAILY_HOME_CONTEXT_TTL = 60

_daily_home_context_cache = {}

_daily_home_context_lock = threading.Lock()


def _get_daily_home_context(user_id, display_date, position_codes=None):
    """首頁專用盤前上下文：只取最值得看的事件，優先自己的持股。

    設計原則：
    1. 首頁不需要 100 筆事件，只需要最相關的少量事件。
    2. 自己持股的重大變化優先。
    3. 其他重大／劇烈市場變化作為補充。
    4. DB 端先縮小候選集，再做少量 Python 排序，避免大型
       ROW_NUMBER/jsonb_agg 對整張 premarket_events 做重運算。
    """
    requested = display_date or taiwan_today()
    key = (str(user_id).strip(), requested.isoformat(),
           tuple(sorted(str(c).strip() for c in (position_codes or []) if str(c).strip())))
    now = time.time()
    with _daily_home_context_lock:
        cached = _daily_home_context_cache.get(key)
        if cached and now - cached.get("at", 0) < _DAILY_HOME_CONTEXT_TTL:
            return cached["value"]

    codes = sorted({str(c).strip() for c in (position_codes or []) if str(c).strip()})
    is_weekend = requested.weekday() >= 5

    conn = get_db_connection()
    try:
        cur = conn.cursor()

        # 日期解析仍與原版相容，但事件本身只抓「必要候選」。
        cur.execute("""
            WITH resolved_display AS (
                SELECT CASE
                    WHEN NOT %s THEN %s::date
                    ELSE COALESCE(
                        (SELECT MIN(briefing_date) FROM premarket_snapshots
                         WHERE briefing_date >= %s),
                        (SELECT MIN(briefing_date) FROM premarket_events
                         WHERE briefing_date >= %s),
                        (SELECT briefing_date FROM premarket_snapshots
                         WHERE snapshot_date <= %s
                         ORDER BY snapshot_date DESC LIMIT 1),
                        (SELECT briefing_date FROM premarket_events
                         WHERE snapshot_date <= %s
                         ORDER BY snapshot_date DESC LIMIT 1),
                        %s::date
                    )
                END AS display_date
            ),
            resolved_source AS (
                SELECT r.display_date,
                       COALESCE(
                           (SELECT snapshot_date FROM premarket_snapshots
                            WHERE briefing_date = r.display_date
                            ORDER BY snapshot_date DESC LIMIT 1),
                           (SELECT snapshot_date FROM premarket_events
                            WHERE briefing_date = r.display_date
                            ORDER BY snapshot_date DESC LIMIT 1),
                           r.display_date
                       ) AS source_date
                FROM resolved_display r
            )
            SELECT r.display_date, r.source_date,
                   s.snapshot_date, s.briefing_date, s.previous_trade_date,
                   s.blackhorse, s.radar, s.market, s.news, s.institutional
            FROM resolved_source r
            LEFT JOIN premarket_snapshots s ON s.snapshot_date = r.source_date
        """, (
            is_weekend, requested,
            requested, requested, requested, requested, requested,
        ))
        base = cur.fetchone()

        if not base:
            value = {
                "snapshot": None,
                "timeline": {
                    "new": [], "ongoing": [], "resolved": [],
                    "previous_date": None, "current": [], "previous": []
                }
            }
        else:
            (resolved_display_date, source_date, snapshot_date, briefing_date,
             previous_trade_date, blackhorse, radar, market, news,
             institutional) = base

            snapshot = None
            if snapshot_date:
                snapshot = {
                    "snapshot_date": snapshot_date.isoformat(),
                    "source_date": source_date.isoformat() if source_date else snapshot_date.isoformat(),
                    "briefing_date": briefing_date.isoformat() if briefing_date else (
                        resolved_display_date.isoformat() if resolved_display_date else requested.isoformat()
                    ),
                    "previous_trade_date": previous_trade_date.isoformat() if previous_trade_date else None,
                    "blackhorse": _premarket_record_list(blackhorse),
                    "radar": _premarket_record_list(radar),
                    "market": _premarket_json_value(market, "dict"),
                    "news": _premarket_record_list(news),
                    "institutional": _premarket_record_map(institutional),
                }

            # 只抓兩個日期、目前使用者/全域事件；最多帶回一個小候選集。
            # event_key + severity + id 有對應索引時可直接縮小掃描範圍。
            cur.execute("""
                SELECT briefing_date, severity, category, title, detail,
                       evidence, event_key, id
                FROM premarket_events
                WHERE briefing_date IN (%s, %s)
                  AND (user_id IS NULL OR user_id = %s)
                ORDER BY
                  CASE severity WHEN 'S' THEN 4 WHEN 'A' THEN 3
                       WHEN 'B' THEN 2 ELSE 1 END DESC,
                  id DESC
                LIMIT 80
            """, (resolved_display_date, source_date, str(user_id).strip()))
            rows = cur.fetchall()

            current = []
            previous = []
            for row in rows:
                event = {
                    "severity": row[1],
                    "category": row[2],
                    "title": row[3],
                    "detail": row[4],
                    "evidence": row[5] or {},
                    "event_key": row[6],
                }
                if row[0] == resolved_display_date:
                    current.append(event)
                elif row[0] == source_date:
                    previous.append(event)

            # 事件本身已經是少量候選；這裡只做「持股相關」與「劇烈程度」
            # 的輕量排序，不再建立整張事件表的 ROW_NUMBER。
            code_set = set(codes)

            def event_code(event):
                evidence = event.get("evidence")
                if not isinstance(evidence, dict):
                    return ""
                for k in ("code", "stock_code", "symbol", "ticker"):
                    value = evidence.get(k)
                    if value:
                        return str(value).strip()
                # 部分舊事件把 code 放在 nested old/new 結構。
                for side in ("new", "old", "current", "previous"):
                    value = evidence.get(side)
                    if isinstance(value, dict):
                        for k in ("code", "stock_code", "symbol", "ticker"):
                            if value.get(k):
                                return str(value[k]).strip()
                return ""

            def severity_score(event):
                return {"S": 4, "A": 3, "B": 2, "C": 1}.get(
                    str(event.get("severity") or "").upper(), 0
                )

            def relevance_score(event):
                code = event_code(event)
                category = str(event.get("category") or "")
                title = str(event.get("title") or "")
                detail = str(event.get("detail") or "")
                text_blob = f"{title} {detail}"
                score = severity_score(event) * 100
                if code and code in code_set:
                    score += 1000
                if category in ("watchlist_position", "watchlist"):
                    score += 250
                # 明確的劇烈變化字樣優先，但不取代持股重大事件。
                if any(term in text_blob for term in (
                    "暴漲", "暴跌", "大漲", "大跌", "漲停", "跌停",
                    "新高", "新低", "劇烈", "重大", "突破", "失守"
                )):
                    score += 80
                return score

            def dedupe_and_pick(events, limit=6):
                seen = set()
                result = []
                for event in sorted(events, key=lambda e: (
                    -relevance_score(e),
                    -severity_score(e)
                )):
                    identity = _change_event_identity(event)
                    if not identity or identity in seen:
                        continue
                    seen.add(identity)
                    result.append(event)
                    if len(result) >= limit:
                        break
                return result

            # 首頁只需要少量 current/previous，timeline 比對也因此非常輕。
            current = dedupe_and_pick(current, 6)
            previous = dedupe_and_pick(previous, 6)

            current_keys = {_change_event_identity(e) for e in current}
            previous_keys = {_change_event_identity(e) for e in previous}
            timeline = {
                "new": [e for e in current if _change_event_identity(e) not in previous_keys],
                "ongoing": [e for e in current if _change_event_identity(e) in previous_keys],
                "resolved": [e for e in previous if _change_event_identity(e) not in current_keys],
                "previous_date": snapshot.get("previous_trade_date") if snapshot else None,
                "current": current,
                "previous": previous,
            }
            value = {"snapshot": snapshot, "timeline": timeline}

    finally:
        release_db_connection(conn)

    with _daily_home_context_lock:
        _daily_home_context_cache[key] = {"at": now, "value": value}
        if len(_daily_home_context_cache) > 500:
            cutoff = now - _DAILY_HOME_CONTEXT_TTL * 2
            for cache_key, entry in list(_daily_home_context_cache.items()):
                if entry.get("at", 0) < cutoff:
                    _daily_home_context_cache.pop(cache_key, None)
    return value
