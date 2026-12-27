"""公司行事曆、除權息、籌碼集保的共用存取。"""
import requests
import threading
import time
from datetime import timedelta
from db_core import get_db_connection, release_db_connection
from institutional_flows import _HotRankDayStore, _INST_STORE, _refresh_in_thread
from shared_snapshots import (
    _load_shared_data_snapshot, _load_shared_data_snapshots_bulk, _save_shared_data_snapshot,
)
from tw_calendar import taiwan_now, taiwan_today


_WB_KLINE_LOCK = threading.Lock()

_ISSUED_SHARES_LOCK = threading.Lock()


def _issued_shares():
    """上市公司發行股數；一天更新一次。剛重啟先用上次存的，在背景抓新的，不讓開頁的人等證交所。"""
    import market_pulse

    def fresh():
        shares = market_pulse.fetch_issued_shares(requests)
        if shares:
            _save_shared_data_snapshot("issued_shares", shares, data_date=taiwan_today())
        return shares

    def refresh():
        if not _ISSUED_SHARES_LOCK.acquire(blocking=False):
            return
        try:
            market_pulse._cached("shares", 86400, fresh)
        finally:
            _ISSUED_SHARES_LOCK.release()

    hit = market_pulse._cache.get("shares")
    if hit and time.time() - hit[0] < 86400:
        return hit[1]
    old = hit[1] if hit else (_load_shared_data_snapshot("issued_shares", 60 * 86400) or {}).get("payload")
    if old:
        _refresh_in_thread(refresh)
        return old
    return market_pulse._cached("shares", 86400, fresh) or {}

_STOCK_MARK_CACHE = {}


def _cached_stock_marks(codes):
    """記憶體裡還新鮮的判讀 {代號: {欄: [字, 色]}}；不連網。"""
    now = taiwan_now()      # Yahoo 約慢 20 分鐘，收盤後半小時內也要勤換，才拿得到最後一筆
    oldest = time.time() - (300 if now.weekday() < 5 and (9, 0) <= (now.hour, now.minute) <= (14, 30) else 1800)
    with _WB_KLINE_LOCK:
        hits = {code: _STOCK_MARK_CACHE.get(code) for code in codes}
    return {code: hit[1] for code, hit in hits.items() if hit and hit[0] > oldest}

_CHIP_STORE = None

_CHIP_STORE_LOCK = threading.Lock()


def _chip_store():
    global _CHIP_STORE
    import chip_data
    with _CHIP_STORE_LOCK:
        if _CHIP_STORE is None:
            def load_many(keys):
                found = _load_shared_data_snapshots_bulk(keys, max_age_seconds=60 * 86400) or {}
                return {k: (v or {}).get("payload") for k, v in found.items() if v}

            def save(key, payload, day):
                _save_shared_data_snapshot(key, payload, data_date=day,
                                           source_meta={"source": "TWSE/TPEx/TDCC 籌碼", "key": key})

            _CHIP_STORE = chip_data.ChipStore(requests, load_many, save,
                                              lambda: taiwan_now().replace(tzinfo=None))
        return _CHIP_STORE

_COMPANY_EVENTS_CACHE = {}

_COMPANY_EVENTS_LOCK = threading.Lock()


def _company_cached(key, ttl, loader):
    hit = _COMPANY_EVENTS_CACHE.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        value = loader()
    except Exception as exc:
        print("⚠️ 公司動態 %s 讀取失敗：%s" % (key, type(exc).__name__), flush=True)
        return hit[1] if hit else None
    with _COMPANY_EVENTS_LOCK:
        _COMPANY_EVENTS_CACHE[key] = (time.time(), value)
        if len(_COMPANY_EVENTS_CACHE) > 200:
            for old in sorted(_COMPANY_EVENTS_CACHE, key=lambda k: _COMPANY_EVENTS_CACHE[k][0])[:50]:
                _COMPANY_EVENTS_CACHE.pop(old, None)
    return value


def _exdiv_placeholder():
    import exdividend
    return exdividend.placeholder()


def _exdiv_schedule(saved_first=False):
    import exdividend

    def load():
        # 證交所有時連不上（曾讓持股頁空等 15 秒還是沒有卡片），抓到就存一份，失敗時先用存著的。
        try:
            items = exdividend.fetch_schedule(requests)
        except Exception:
            saved = _load_shared_data_snapshot("exdiv_schedule:v1", 7 * 86400)
            items = ((saved or {}).get("payload") or {}).get("items")
            if not items:
                raise
            return items
        _save_shared_data_snapshot("exdiv_schedule:v1", {"items": items})
        return items

    if saved_first and "exdiv_schedule" not in _COMPANY_EVENTS_CACHE:
        saved = _load_shared_data_snapshot("exdiv_schedule:v1", 86400)
        items = ((saved or {}).get("payload") or {}).get("items")
        if items:
            return items
    return _company_cached("exdiv_schedule", 6 * 3600, load) or []


def _company_event_store(strict=False):
    """公司事件庫。strict：庫裡明明有、只是這次沒讀到時丟出錯誤，別把它當成第一次建庫而蓋掉。"""
    import company_events
    keep = 60 * 86400
    snap = _load_shared_data_snapshot(company_events.STORE_KEY, max_age_seconds=keep)
    payload = (snap or {}).get("payload") or {}
    if strict and not payload.get("events"):
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM shared_data_snapshots WHERE snapshot_key = %s AND computed_at > NOW() - %s * INTERVAL '1 second'",
                        (company_events.STORE_KEY, keep))
            exists = cur.fetchone()
            conn.rollback()
            cur.close()
        finally:
            release_db_connection(conn)
        if exists:
            raise RuntimeError("公司事件庫暫時讀不到")
    return payload


def _recent_exright_codes(user_id, days=30):
    """近期已做過除權調整（自動或手動）的代號；持股頁就不再跳「偵測到可能已除權」。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        since = taiwan_today() - timedelta(days=days)
        cur.execute("""SELECT code FROM exright_auto_applied WHERE user_id=%s AND ex_date >= %s
                       UNION SELECT code FROM position_change_logs
                       WHERE user_id=%s AND source='exright' AND trade_date >= %s""",
                    (str(user_id), since, str(user_id), since))
        codes = {str(r[0]) for r in cur.fetchall()}
        conn.rollback()
        cur.close()
        return codes
    finally:
        release_db_connection(conn)


def _inst_rows(days=25, codes=None, with_dealer=False):
    """inst_history 近幾週的外資／投信買賣超（張）：[(code, date, name, foreign, trust)]。

    不指定代號時是全市場，讀共用的那一份。
    """
    if not codes:
        return [row[:6 if with_dealer else 5] for row in _INST_STORE.window(days)]
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        since = taiwan_today() - timedelta(days=days)
        cols = "code, trade_date, name, foreign_net_lots, trust_net_lots" + (", dealer_net_lots" if with_dealer else "")
        cur.execute(f"""SELECT {cols} FROM inst_history
                       WHERE trade_date >= %s AND code = ANY(%s)""", (since, list(codes)))
        rows = cur.fetchall()
        conn.rollback()
        cur.close()
        return rows
    finally:
        release_db_connection(conn)


def _latest_close_day():
    """最近一份官方收盤：(日期, {代號: 列})；讀不到時是 (None, {})。"""
    import hot_rank
    try:
        days = hot_rank.collect_days(taiwan_now().replace(tzinfo=None), requests, _HotRankDayStore(), need=1)
        return days[0] if days else (None, {})
    except Exception:
        return None, {}


def _latest_close_rows():
    return _latest_close_day()[1]
