"""功能開關與維護模式。"""
import html
import threading
import time
from datetime import datetime, timedelta, timezone
from db_core import get_db_connection, release_db_connection
from page_shell import render_page
from user_accounts import is_admin


# =========================
# 管理員後台（V82：Dashboard / 資料更新 / LINE / 歷史交易 / 功能開關）
# =========================
_ADMIN_FEATURE_DEFAULTS = {
    'portfolio': ('今日／組合分析', True),
    'positions': ('持股管理', True),
    'trades': ('交易紀錄', True),
    'leaderboard': ('排行榜', True),
    'screener': ('選股實驗室', True),
    'blackhorse': ('黑馬選股', True),
    'radar': ('技術雷達', True),
    'chips': ('籌碼超人', True),
    'etf': ('主動 ETF', True),
    'settings': ('提醒／設定', True),
    'premarket': ('盤前簡報', True),
    'more': ('更多功能', True),
    'line_anomaly': ('LINE 異常推播', True),
    'line_daily': ('LINE 每日推播', True),
    'backtest_lab': ('回測實驗室', True),
}

_FEATURE_TABLE_READY = False

_FEATURE_TABLE_LOCK = threading.Lock()


def _ensure_admin_feature_table():
    global _FEATURE_TABLE_READY
    if _FEATURE_TABLE_READY:
        return True
    with _FEATURE_TABLE_LOCK:
        if _FEATURE_TABLE_READY:
            return True
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("CREATE TABLE IF NOT EXISTS admin_feature_flags (feature_key TEXT PRIMARY KEY, enabled BOOLEAN NOT NULL DEFAULT TRUE, updated_by TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())")
            for key, (_label, default) in _ADMIN_FEATURE_DEFAULTS.items():
                cur.execute("INSERT INTO admin_feature_flags (feature_key, enabled) VALUES (%s, %s) ON CONFLICT (feature_key) DO NOTHING", (key, bool(default)))
            conn.commit(); cur.close(); _FEATURE_TABLE_READY = True; return True
        except Exception as exc:
            try: conn.rollback()
            except Exception: pass
            print(f'⚠️ 管理功能開關初始化失敗：{exc}'); return False
        finally:
            release_db_connection(conn)

_ADMIN_FEATURE_FLAGS_CACHE = {'at': -1e9, 'value': None}

_ADMIN_FEATURE_FLAGS_CACHE_SECONDS = 15


def _admin_feature_flags():
    # 每個 /web 請求都會檢查功能開關；資料庫在遠端，每查一次約 0.6 秒。
    # 同一個 process 內短暫重用結果，管理員改開關時會立刻清掉快取。
    cached = _ADMIN_FEATURE_FLAGS_CACHE
    if cached['value'] is not None and time.monotonic() - cached['at'] < _ADMIN_FEATURE_FLAGS_CACHE_SECONDS:
        return {key: dict(info) for key, info in cached['value'].items()}
    value = _load_admin_feature_flags()
    _ADMIN_FEATURE_FLAGS_CACHE.update(at=time.monotonic(), value=value)
    return {key: dict(info) for key, info in value.items()}


def _load_admin_feature_flags():
    _ensure_admin_feature_table()
    conn = get_db_connection()
    try:
        cur = conn.cursor(); cur.execute("SELECT feature_key, enabled, updated_by, updated_at FROM admin_feature_flags ORDER BY feature_key")
        rows = cur.fetchall(); cur.close(); out = {}
        for key, enabled, updated_by, updated_at in rows:
            if key not in _ADMIN_FEATURE_DEFAULTS:
                continue
            label = _ADMIN_FEATURE_DEFAULTS[key][0]
            out[key] = {'label':label, 'enabled':bool(enabled), 'updated_by':updated_by, 'updated_at':updated_at}
        for key,(label,default) in _ADMIN_FEATURE_DEFAULTS.items():
            out.setdefault(key, {'label':label,'enabled':default,'updated_by':None,'updated_at':None})
        return out
    except Exception as exc:
        print(f'⚠️ 讀取功能開關失敗：{exc}')
        return {key:{'label':label,'enabled':default,'updated_by':None,'updated_at':None} for key,(label,default) in _ADMIN_FEATURE_DEFAULTS.items()}
    finally:
        release_db_connection(conn)


def _set_admin_feature_flag(key, enabled, updated_by):
    try:
        return _store_admin_feature_flag(key, enabled, updated_by)
    finally:
        _ADMIN_FEATURE_FLAGS_CACHE.update(at=-1e9, value=None)


def _store_admin_feature_flag(key, enabled, updated_by):
    if key not in _ADMIN_FEATURE_DEFAULTS: return False
    _ensure_admin_feature_table(); conn=get_db_connection()
    try:
        cur=conn.cursor(); cur.execute("UPDATE admin_feature_flags SET enabled=%s, updated_by=%s, updated_at=NOW() WHERE feature_key=%s", (bool(enabled),str(updated_by),key))
        ok=cur.rowcount==1; conn.commit(); cur.close(); return ok
    except Exception as exc:
        try: conn.rollback()
        except Exception: pass
        print(f'⚠️ 更新功能開關失敗：{exc}'); return False
    finally:
        release_db_connection(conn)


def _admin_feature_enabled(key, default=True):
    try:
        info = _admin_feature_flags().get(str(key))
        return bool(info.get('enabled')) if info is not None else bool(default)
    except Exception:
        return bool(default)


def _admin_feature_block(uid, key):
    if is_admin(uid) or _admin_feature_enabled(key):
        return None
    label = _ADMIN_FEATURE_DEFAULTS.get(key, (key, False))[0]
    body = f'''<div class="more-hero"><div class="eyebrow">功能暫停</div><h1>🔒 {html.escape(label)}</h1><p>這項功能目前由管理員暫時關閉，資料沒有被刪除。開啟後即可恢復使用。</p></div><div class="more-group"><div class="more-note">目前狀態：🔴 關閉<br>請由管理員到「更多 → 管理員後台 → 功能開關」開啟。</div></div>'''
    return render_page(f'{label}暫停', body, 'more'), 403

# =========================
# 管理員維護模式（V81）
# =========================
_MAINT_TABLE_READY = False

_MAINT_TABLE_LOCK = threading.Lock()


def _ensure_maintenance_table():
    global _MAINT_TABLE_READY
    if _MAINT_TABLE_READY: return True
    with _MAINT_TABLE_LOCK:
        if _MAINT_TABLE_READY: return True
        conn=None
        try:
            conn=get_db_connection()
            cur=conn.cursor()
            cur.execute("CREATE TABLE IF NOT EXISTS web_maintenance_mode (id INTEGER PRIMARY KEY, enabled BOOLEAN NOT NULL DEFAULT FALSE, scheduled_start TIMESTAMPTZ NULL, estimated_end TIMESTAMPTZ NULL, reason TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())")
            cur.execute("INSERT INTO web_maintenance_mode (id,enabled) VALUES (1,FALSE) ON CONFLICT (id) DO NOTHING")
            conn.commit(); cur.close(); _MAINT_TABLE_READY=True; return True
        except Exception as exc:
            if conn is not None:
                try: conn.rollback()
                except Exception: pass
            print(f"❌ 維護模式資料表初始化失敗：{exc}"); return False
        finally:
            if conn is not None: release_db_connection(conn)

_MAINTENANCE_STATE_CACHE = {'at': -1e9, 'value': None}

_MAINTENANCE_STATE_CACHE_SECONDS = 15


def _maintenance_state():
    # _enforce_web_maintenance 在每個 /web 請求前都會呼叫；短暫重用結果，
    # 避免每次換頁都多等一次遠端資料庫來回。讀取失敗的結果不快取。
    cached = _MAINTENANCE_STATE_CACHE
    if cached['value'] is not None and time.monotonic() - cached['at'] < _MAINTENANCE_STATE_CACHE_SECONDS:
        return dict(cached['value'])
    value = _load_maintenance_state()
    if value.get('ok'):
        _MAINTENANCE_STATE_CACHE.update(at=time.monotonic(), value=dict(value))
    return value


def _load_maintenance_state():
    if not _ensure_maintenance_table(): return {"ok":False,"active":False,"enabled":False}
    conn=None
    try:
        conn=get_db_connection()
        cur=conn.cursor(); cur.execute("SELECT enabled,scheduled_start,estimated_end,reason,updated_by,updated_at FROM web_maintenance_mode WHERE id=1"); row=cur.fetchone(); cur.close()
        if not row: return {"ok":True,"active":False,"enabled":False}
        enabled,start,end,reason,updated_by,updated_at=row; now=datetime.now(timezone.utc); active=bool(enabled)
        if start is not None and start>now: active=False
        if end is not None and end<=now: active=False
        return {"ok":True,"active":active,"enabled":bool(enabled),"scheduled_start":start.isoformat() if start else None,"estimated_end":end.isoformat() if end else None,"reason":str(reason or ""),"updated_by":str(updated_by or ""),"updated_at":updated_at.isoformat() if updated_at else None}
    except Exception as exc:
        print(f"❌ 讀取維護模式失敗：{exc}"); return {"ok":False,"active":False,"enabled":False}
    finally:
        if conn is not None: release_db_connection(conn)


def _set_maintenance(enabled=True,scheduled_start=None,estimated_end=None,reason="",updated_by=""):
    try:
        return _store_maintenance(enabled, scheduled_start, estimated_end, reason, updated_by)
    finally:
        _MAINTENANCE_STATE_CACHE.update(at=-1e9, value=None)


def _store_maintenance(enabled=True,scheduled_start=None,estimated_end=None,reason="",updated_by=""):
    if not _ensure_maintenance_table(): return False
    conn=None
    try:
        conn=get_db_connection()
        cur=conn.cursor(); cur.execute("UPDATE web_maintenance_mode SET enabled=%s,scheduled_start=%s,estimated_end=%s,reason=%s,updated_by=%s,updated_at=NOW() WHERE id=1",(bool(enabled),scheduled_start,estimated_end,str(reason or "")[:500],str(updated_by or "")[:200])); conn.commit(); cur.close(); return True
    except Exception as exc:
        if conn is not None:
            try: conn.rollback()
            except Exception: pass
        print(f"❌ 更新維護模式失敗：{exc}"); return False
    finally:
        if conn is not None: release_db_connection(conn)


def _parse_admin_datetime(value):
    if value in (None,""): return None
    try:
        dt=datetime.fromisoformat(str(value).strip().replace("Z","+00:00"))
        if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone(timedelta(hours=8)))
        return dt.astimezone(timezone.utc)
    except Exception: return None
