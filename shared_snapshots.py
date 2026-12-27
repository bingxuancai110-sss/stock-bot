"""共用快照：存進資料庫、讀回來、記憶體裡的短期備份。"""
import json
import os
import snapshot_cache
import threading
import time
from datetime import datetime, timezone
from db_core import get_db_connection, release_db_connection


_SHARED_SNAPSHOT_MEMORY_TTL = max(1.0, float(os.environ.get("SHARED_SNAPSHOT_MEMORY_TTL_SECONDS", "300")))

_SHARED_SNAPSHOT_MEMORY_CACHE = {}

_SHARED_SNAPSHOT_MEMORY_LOCK = threading.RLock()

_SHARED_SNAPSHOT_MAX_AGE = {
    "stock_info_map": 7 * 86400,
    "monthly_revenue": 3 * 86400,
    "valuation": 2 * 86400,
    "screener_blackhorse": 3 * 86400,
    "screener_radar": 3 * 86400,
    "leaderboard_page": 3 * 86400,
    "chips_superman": 3 * 86400,
    "etf_catalog": 86400,
    "etf_product_metrics": 3 * 86400,
    "etf_distribution_history": 3 * 86400,
    "turning_observation": 900,
    "etf_product_rankings": 3 * 86400,
}


def _save_shared_data_snapshot(snapshot_key, payload, data_date=None,
                               source_meta=None):
    """把可追溯的非即時資料保存到 Supabase；失敗不可阻塞原本流程。"""
    if not snapshot_key or payload is None:
        return False
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO shared_data_snapshots
                (snapshot_key, data_date, computed_at, payload, source_meta)
            VALUES (%s, %s, NOW(), CAST(%s AS JSONB), CAST(%s AS JSONB))
            ON CONFLICT (snapshot_key) DO UPDATE SET
                data_date = EXCLUDED.data_date,
                computed_at = EXCLUDED.computed_at,
                payload = EXCLUDED.payload,
                source_meta = EXCLUDED.source_meta
            """,
            (str(snapshot_key), data_date,
             json.dumps(payload, ensure_ascii=False, separators=(",", ":"),
                         default=lambda obj: obj.isoformat() if hasattr(obj, "isoformat") else str(obj)),
             json.dumps(source_meta or {}, ensure_ascii=False,
                        separators=(",", ":"),
                        default=lambda obj: obj.isoformat() if hasattr(obj, "isoformat") else str(obj))),
        )
        conn.commit()
        cur.close()
        cached_value = {
            "data_date": data_date,
            "computed_at": datetime.now(timezone.utc),
            "payload": payload,
            "source_meta": source_meta or {},
        }
        with _SHARED_SNAPSHOT_MEMORY_LOCK:
            _SHARED_SNAPSHOT_MEMORY_CACHE[str(snapshot_key)] = {
                "at": time.monotonic(), "value": cached_value
            }
        return True
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ 保存共享資料快照失敗 {snapshot_key}: {exc}")
        return False
    finally:
        release_db_connection(conn)


def _delete_shared_data_snapshot(snapshot_key):
    """刪除需要立即失效的共享快照；失敗只記錄，不阻塞原本寫入。"""
    if not snapshot_key:
        return False
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM shared_data_snapshots WHERE snapshot_key = %s",
                    (str(snapshot_key),))
        deleted = cur.rowcount
        conn.commit()
        cur.close()
        with _SHARED_SNAPSHOT_MEMORY_LOCK:
            _SHARED_SNAPSHOT_MEMORY_CACHE.pop(str(snapshot_key), None)
        return deleted > 0
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ 刪除共享資料快照失敗 {snapshot_key}: {exc}")
        return False
    finally:
        release_db_connection(conn)


def _load_shared_data_snapshot(snapshot_key, max_age_seconds=None, *, bypass_memory=False):
    """讀取 Supabase 共享快照；先查短 TTL 記憶體快取，過期才回資料庫。"""
    key = str(snapshot_key)
    max_age = (_SHARED_SNAPSHOT_MAX_AGE.get(key, 86400)
               if max_age_seconds is None else float(max_age_seconds))
    now_mono = time.monotonic()

    # 這是「共享快照」而非即時價格；最多快取數秒，明確縮短重複連線等待，
    # 同時保留寫入／刪除時即時更新或失效的機制。
    with _SHARED_SNAPSHOT_MEMORY_LOCK:
        entry = _SHARED_SNAPSHOT_MEMORY_CACHE.get(key)
        if not bypass_memory and entry and now_mono - entry.get("at", 0.0) <= min(_SHARED_SNAPSHOT_MEMORY_TTL, max_age):
            cached = entry.get("value") or {}
            computed_at = cached.get("computed_at")
            try:
                if computed_at:
                    computed_at = (computed_at if computed_at.tzinfo
                                   else computed_at.replace(tzinfo=timezone.utc))
                    age = (datetime.now(timezone.utc) - computed_at).total_seconds()
                    if 0 <= age <= max_age and cached.get("payload"):
                        return dict(cached)
            except Exception:
                pass
            _SHARED_SNAPSHOT_MEMORY_CACHE.pop(key, None)

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        row = snapshot_cache.CACHE.read(cur, [key]).get(key)
        cur.close()
    except Exception as exc:
        print(f"⚠️ 讀取共享資料快照失敗 {key}: {exc}")
        row = None
    finally:
        release_db_connection(conn)
    if not row:
        return None
    data_date, computed_at, payload, source_meta = row
    try:
        if computed_at:
            computed_at = (computed_at if computed_at.tzinfo
                           else computed_at.replace(tzinfo=timezone.utc))
            age = (datetime.now(timezone.utc) - computed_at).total_seconds()
            if age < 0 or age > max_age:
                return None
        if not payload:
            return None
        value = {"data_date": data_date, "computed_at": computed_at,
                 "payload": payload, "source_meta": source_meta or {}}
        with _SHARED_SNAPSHOT_MEMORY_LOCK:
            _SHARED_SNAPSHOT_MEMORY_CACHE[key] = {"at": time.monotonic(), "value": value}
            if len(_SHARED_SNAPSHOT_MEMORY_CACHE) > 128:
                oldest = sorted(_SHARED_SNAPSHOT_MEMORY_CACHE.items(),
                                key=lambda item: item[1].get("at", 0.0))[:32]
                for old_key, _ in oldest:
                    _SHARED_SNAPSHOT_MEMORY_CACHE.pop(old_key, None)
        return value
    except Exception as exc:
        print(f"⚠️ 解析共享資料快照失敗 {key}: {exc}")
        return None


def _load_shared_data_snapshots_bulk(snapshot_keys, max_age_seconds=None):
    """一次 DB round-trip 讀取多個共享快照，並預熱既有單筆讀取會使用的記憶體快取。"""
    keys = list(dict.fromkeys(str(k).strip() for k in (snapshot_keys or []) if str(k).strip()))
    if not keys:
        return {}
    now_mono = time.monotonic()
    now_utc = datetime.now(timezone.utc)
    result = {}
    missing = []
    # 先從進程記憶體命中；只把缺失／過期的 key 交給資料庫。
    with _SHARED_SNAPSHOT_MEMORY_LOCK:
        for key in keys:
            max_age = float(max_age_seconds if max_age_seconds is not None
                            else _SHARED_SNAPSHOT_MAX_AGE.get(key, 86400))
            entry = _SHARED_SNAPSHOT_MEMORY_CACHE.get(key)
            cached = (entry or {}).get("value") or {}
            computed_at = cached.get("computed_at")
            fresh = False
            if entry and now_mono - entry.get("at", 0.0) <= min(_SHARED_SNAPSHOT_MEMORY_TTL, max_age):
                try:
                    if computed_at:
                        computed_at = (computed_at if computed_at.tzinfo
                                       else computed_at.replace(tzinfo=timezone.utc))
                        age = (now_utc - computed_at).total_seconds()
                        fresh = 0 <= age <= max_age and bool(cached.get("payload"))
                except Exception:
                    fresh = False
            if fresh:
                result[key] = dict(cached)
            else:
                if entry:
                    _SHARED_SNAPSHOT_MEMORY_CACHE.pop(key, None)
                missing.append(key)
    if not missing:
        return result

    started = time.monotonic()
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        row_by_key = snapshot_cache.CACHE.read(cur, missing)
        cur.close()
    except Exception as exc:
        print("⚠️ 批次讀取共享快照失敗（%s keys）：%s" % (len(missing), exc), flush=True)
        return result
    finally:
        if conn is not None:
            release_db_connection(conn)

    cache_updates = {}
    for key in missing:
        row = row_by_key.get(key)
        if not row:
            result[key] = None
            continue
        data_date, computed_at, payload, source_meta = row
        max_age = float(max_age_seconds if max_age_seconds is not None
                            else _SHARED_SNAPSHOT_MAX_AGE.get(key, 86400))
        try:
            if computed_at:
                computed_at = (computed_at if computed_at.tzinfo
                               else computed_at.replace(tzinfo=timezone.utc))
                age = (now_utc - computed_at).total_seconds()
                if age < 0 or age > max_age:
                    result[key] = None
                    continue
            if not payload:
                result[key] = None
                continue
            value = {"data_date": data_date, "computed_at": computed_at,
                     "payload": payload, "source_meta": source_meta or {}}
            result[key] = value
            cache_updates[key] = {"at": time.monotonic(), "value": value}
        except Exception as exc:
            print("⚠️ 解析批次共享快照失敗 %s：%s" % (key, exc), flush=True)
            result[key] = None
    with _SHARED_SNAPSHOT_MEMORY_LOCK:
        _SHARED_SNAPSHOT_MEMORY_CACHE.update(cache_updates)
        if len(_SHARED_SNAPSHOT_MEMORY_CACHE) > 128:
            oldest = sorted(_SHARED_SNAPSHOT_MEMORY_CACHE.items(),
                            key=lambda item: item[1].get("at", 0.0))[:32]
            for old_key, _entry in oldest:
                _SHARED_SNAPSHOT_MEMORY_CACHE.pop(old_key, None)
    print("⚡ 共享快照批次讀取 %s keys：有效 %s 筆，%.0fms" % (
        len(missing), sum(1 for k in missing if result.get(k)),
        (time.monotonic() - started) * 1000), flush=True)
    return result

import market_scan_memory
market_scan_memory.register(globals())
