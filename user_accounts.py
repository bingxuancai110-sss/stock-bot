"""帳號：登入權杖、表單驗證、風格、靜音時段、自選股、使用紀錄、LINE 帳號對照。"""
import hashlib
import hmac
import html
import json
import line_link as _line_link
import math
import os
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from db_core import connection_pool, get_db_connection, release_db_connection
from flask import request
from stock_quotes import get_market_map, normalize_code, stock_display_name
from tw_calendar import as_taiwan_datetime, taiwan_now, taiwan_today


WEB_UI_THEMES = {
    "mist": {"label": "經典霧藍", "description": "淺灰藍底、深藍主卡、白色圓角卡片，預設樣子。", "page": "#F1F4F7", "surface": "#FFFFFF", "soft": "#E9EEF2", "ink": "#243647", "muted": "#708092", "line": "#DCE3E9", "brand": "#244D68", "hero": "#244D68", "radius": 12, "font": "sans"},
    "night": {"label": "夜間深色", "description": "深藍黑底配淺色字，晚上看盤不刺眼。", "page": "#0F161E", "surface": "#17212C", "soft": "#1F2C38", "ink": "#E8EFF4", "muted": "#8E9EAA", "line": "#2C3B48", "brand": "#7DB9D6", "hero": "#1D3B4D", "radius": 12, "font": "sans"},
    "paper": {"label": "財經報刊", "description": "米色紙張、襯線字、方角黑線框，像在讀財經報紙。", "page": "#F2ECDF", "surface": "#FBF7EE", "soft": "#EDE5D4", "ink": "#1C1915", "muted": "#776E61", "line": "#1C1915", "brand": "#1C1915", "hero": "#1C1915", "radius": 0, "font": "serif"},
    "vivid": {"label": "活力漸層", "description": "淡紫粉底、紫粉漸層主卡與按鈕、大圓角。", "page": "#F3F0FF", "surface": "#FFFFFF", "soft": "#EEE9FF", "ink": "#1F1A3D", "muted": "#7C76A0", "line": "#E4DDFB", "brand": "#6A4CF0", "hero": "#9A4DE6", "radius": 16, "font": "sans"},
    "glass": {"label": "毛玻璃", "description": "彩色光暈背景、半透明霧面卡片，像 iPhone 的控制中心。", "page": "#E9ECFA", "surface": "#FFFFFF", "soft": "#F1F2FD", "ink": "#1B2240", "muted": "#7C84A6", "line": "#FFFFFF", "brand": "#3D63F2", "hero": "#5A5FF0", "radius": 16, "font": "sans"},
    "neon": {"label": "霓虹夜光", "description": "深紫夜色、青色重點、會發光的邊框，像夜晚的城市招牌。", "page": "#0A0820", "surface": "#141133", "soft": "#1C1842", "ink": "#F2F0FF", "muted": "#8A85B8", "line": "#3A3270", "brand": "#2DE2FF", "hero": "#2A1873", "radius": 14, "font": "sans"},
    "pop": {"label": "漫畫方塊", "description": "奶油黃底、粗黑框、硬陰影、黃色按鈕，活潑好認。", "page": "#FFF3D1", "surface": "#FFFFFF", "soft": "#FFF8E6", "ink": "#111111", "muted": "#6B6355", "line": "#111111", "brand": "#111111", "hero": "#FFD43B", "radius": 12, "font": "sans"},
}

# 舊版配色名稱（帳號裡可能還存著）對應到最接近的新風格。
WEB_UI_THEME_ALIASES = {
    "warm": "mist", "stone": "mist", "forest": "mist", "ocean": "mist", "mint": "mist", "mono": "mist",
    "terminal": "night",
    "sand": "paper", "coral": "vivid", "plum": "vivid",
}

_WEB_UI_THEME_CACHE = {}

_WEB_UI_THEME_CACHE_LOCK = threading.Lock()

_WEB_UI_THEME_CACHE_SECONDS = 3600.0


class _CachedThemeStore:
    """每次 render_page 都要知道配色；以前每次都另開一條新 DB 連線查，
    Render→Supabase 光握手加查詢就 2～3 秒，外框和內容片段各一次。
    只有這個 process 會改配色（單一 worker），所以存檔時直接更新快取。"""

    def __init__(self, inner):
        self.inner = inner

    def read(self, uid):
        key = str(uid or "").strip()
        now = time.monotonic()
        with _WEB_UI_THEME_CACHE_LOCK:
            hit = _WEB_UI_THEME_CACHE.get(key)
        if hit and now - hit[0] < _WEB_UI_THEME_CACHE_SECONDS:
            return hit[1]
        theme = self.inner.read(uid)
        with _WEB_UI_THEME_CACHE_LOCK:
            _WEB_UI_THEME_CACHE[key] = (now, theme)
        return theme

    def save(self, uid, selected):
        key = str(uid or "").strip()
        with _WEB_UI_THEME_CACHE_LOCK:
            _WEB_UI_THEME_CACHE.pop(key, None)
        theme = self.inner.save(uid, selected)
        with _WEB_UI_THEME_CACHE_LOCK:
            _WEB_UI_THEME_CACHE[key] = (time.monotonic(), theme)
        return theme


def _theme_preferences_store():
    from settings_theme import ThemeStore
    # 借用共用連線池，不再每次重新建立 TLS 連線。
    return _CachedThemeStore(ThemeStore(get_db_connection, release_db_connection,
                                        WEB_UI_THEMES, WEB_UI_THEME_ALIASES))


def get_web_ui_theme(user_id):
    if not str(user_id or "").strip():
        return "mist"
    try:
        return _theme_preferences_store().read(user_id)
    except Exception as exc:
        print("讀取網站配色偏好未確認：" + type(exc).__name__, flush=True)
        return "mist"


def save_web_ui_theme(user_id, theme):
    try:
        return _theme_preferences_store().save(user_id, str(theme or "").strip()) == theme
    except Exception as exc:
        print("儲存網站配色偏好未確認：" + type(exc).__name__, flush=True)
        return False


def get_portfolio_target_weights(user_id):
    """Read target percentages for one user; target weights never alter actual positions."""
    uid = str(user_id or "").strip()
    if not uid:
        return {}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT code, target_pct FROM portfolio_target_weights WHERE user_id=%s",
            (uid,))
        result = {str(code): float(value) for code, value in cur.fetchall()}
        cur.close()
        return result
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"⚠️ 讀取目標持股比例失敗：{type(exc).__name__}", flush=True)
        return {}
    finally:
        release_db_connection(conn)


def get_portfolio_cash(user_id):
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT portfolio_cash FROM user_profile WHERE user_id=%s", (user_id,))
            row = cur.fetchone()
            return float(row[0]) if row else 0.0
    except Exception as exc:
        if conn is not None:
            conn.rollback()
        print("⚠️ 讀取現金餘額失敗：" + type(exc).__name__, flush=True)
        return None
    finally:
        if conn is not None:
            release_db_connection(conn)


def save_portfolio_cash(user_id, raw):
    from decimal import Decimal
    raw = str(raw or "").strip().replace(",", "")
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", raw):
        return None, "請輸入有效的台幣金額，最小為 0 元，最多兩位小數。", 400
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO user_profile(user_id, portfolio_cash)
                VALUES (%s, %s) ON CONFLICT(user_id) DO UPDATE
                SET portfolio_cash=EXCLUDED.portfolio_cash
                RETURNING portfolio_cash""", (user_id, Decimal(raw)))
            saved = cur.fetchone()[0]
        conn.commit()
        return str(saved), "", 200
    except Exception as exc:
        if conn is not None:
            conn.rollback()
        print("⚠️ 儲存現金餘額未確認：" + type(exc).__name__, flush=True)
        return None, "暫時無法確認儲存，金額已保留，可以再試一次。", 503
    finally:
        if conn is not None:
            release_db_connection(conn)


def save_portfolio_target_weights(user_id, weights):
    """Persist a complete, validated 100% target allocation for current holdings."""
    uid = str(user_id or "").strip()
    if not uid:
        return False, "無法辨識使用者，沒有儲存。"
    if not isinstance(weights, dict) or not weights:
        return False, "目前沒有可設定的持股。"
    cleaned = {}
    try:
        for code, value in weights.items():
            code = normalize_code(code)
            if not code:
                return False, "持股代號無效，沒有儲存。"
            pct = float(value)
            if pct < 0 or pct > 100:
                return False, f"{code} 的目標比例必須介於 0% 到 100%。"
            if not math.isfinite(pct):
                return False, f"{code} 的目標比例不是有效數字。"
            cleaned[code] = round(pct, 2)
    except (TypeError, ValueError):
        return False, "請確認每檔目標比例都是有效數字。"
    total = sum(cleaned.values())
    if abs(total - 100.0) > 0.05:
        return False, f"目標比例合計目前為 {total:.2f}%，必須等於 100% 才能儲存。"

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        # Replace the user's active allocation as one transaction so sold holdings
        # cannot leave stale target rows that unexpectedly reappear on a later rebuy.
        cur.execute("DELETE FROM portfolio_target_weights WHERE user_id=%s", (uid,))
        for code, pct in cleaned.items():
            cur.execute("""
                INSERT INTO portfolio_target_weights (user_id, code, target_pct, updated_at)
                VALUES (%s, %s, %s, NOW())
                ON CONFLICT (user_id, code) DO UPDATE SET
                    target_pct=EXCLUDED.target_pct, updated_at=NOW()
            """, (uid, code, pct))
        conn.commit()
        cur.close()
        return True, f"目標配置已儲存（合計 {total:.2f}%）。"
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"⚠️ 儲存目標持股比例失敗：{type(exc).__name__}", flush=True)
        return False, "儲存失敗，資料庫沒有確認完成；請稍後再試。"
    finally:
        release_db_connection(conn)

FEATURE_LABELS = {
    "leaderboard": "排行榜",
    "blackhorse": "黑馬",
    "radar": "雷達",
    "portfolio": "組合分析",
    "web_entry": "網頁",
    "trades": "紀錄",
    "compare": "比較",
    "positions": "自選",
    "news": "新聞",
    "premarket": "盤前",
    "debrief": "解盤",
    "chips": "籌碼超人",
    "positions_export": "持股匯出",
    "quote": "個股查詢",
    "screener": "選股",
    "settings": "設定",
    "more": "更多",
    "admin": "管理",
}

_LINE_MAP_CACHE_SECONDS = 30

_LINE_MAP_CACHE = {}

_LINE_MAP_LOCK = threading.Lock()

_LINE_LINK_FAILS = _line_link.FailureGate()


def _line_map_forget():
    with _LINE_MAP_LOCK:
        _LINE_MAP_CACHE.clear()


def _line_map_lookup(kind, key, fetch):
    now = time.monotonic()
    with _LINE_MAP_LOCK:
        hit = _LINE_MAP_CACHE.get((kind, key))
        if hit and now - hit[0] < _LINE_MAP_CACHE_SECONDS:
            return hit[1]
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        value = fetch(cur)
        conn.rollback()
        cur.close()
    finally:
        release_db_connection(conn)
    with _LINE_MAP_LOCK:
        _LINE_MAP_CACHE[(kind, key)] = (now, value)
    return value


def _line_chat_id(user_id):
    """帳號要送 LINE 時的對象：LINE 建立的帳號就是自己，其他帳號看有沒有綁 LINE。"""
    uid = str(user_id or "").strip()
    if not uid or _line_link.is_line_native(uid):
        return uid or None
    try:
        row = _line_map_lookup("account", uid, lambda cur: _line_link.link_for_account(cur, uid))
        return str(row[0]) if row else None
    except Exception as exc:
        print(f"⚠️ 讀取 LINE 綁定失敗：{type(exc).__name__}", flush=True)
        return None


def _account_for_line(line_user_id):
    """LINE 對話代表的帳號：綁到 Google 帳號時就是那個帳號，否則就是 LINE 自己。"""
    line_uid = str(line_user_id or "").strip()
    if not line_uid:
        return line_uid
    try:
        account = _line_map_lookup("line", line_uid, lambda cur: _line_link.account_for_line(cur, line_uid))
        return account or line_uid
    except Exception as exc:
        print(f"⚠️ 讀取 LINE 綁定失敗：{type(exc).__name__}", flush=True)
        return line_uid


def infer_line_feature(text):
    raw = (text or "").strip()
    exact = {
        "盤前": "premarket", "解盤": "debrief", "黑馬": "radar", "選股": "radar",
        "雷達": "radar", "籌碼": "chips", "籌碼超人": "chips", "轉折": "chips", "波段": "swing",
        "自選": "positions", "新聞": "news", "網頁": "web_entry",
        "持股": "positions_export", "庫存": "positions_export",
        "匯出持股": "positions_export", "持股匯出": "positions_export",
        "網頁版": "web_entry", "排行榜": "leaderboard", "紀錄": "trades",
        "比較": "compare", "管理": "admin", "使用者名單": "admin",
        "今日活躍": "admin", "沉睡使用者": "admin", "功能統計": "admin",
        "流失": "admin", "可能流失": "admin",
    }
    if raw in exact:
        return exact[raw]
    if raw.startswith(("加 ", "加")) or raw.startswith(("刪 ", "刪")) or raw.startswith("分類"):
        return "positions"
    if normalize_code(raw):
        return "quote"
    return None


def record_activity(user_id, feature, action="open", source="line", metadata=None):
    """記錄功能使用，不寫入持股內容；失敗時不影響原本功能。"""
    uid = str(user_id).strip()
    if not uid or not feature:
        return
    meta = metadata if isinstance(metadata, dict) else {}
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO activity_log
               (user_id, feature, action, source, metadata, occurred_at)
               VALUES (%s, %s, %s, %s, %s::jsonb, NOW())""",
            (uid, str(feature), str(action), str(source), json.dumps(meta, ensure_ascii=False)))
        cur.execute(
            """UPDATE users
               SET last_seen = NOW(), last_feature = %s,
                   activity_count = COALESCE(activity_count, 0) + 1
               WHERE user_id = %s""",
            (str(feature), uid))
        conn.commit()
        cur.close()
    except Exception as exc:
        # Page-view logging is best-effort. A stale pooled DB connection must
        # never turn an otherwise available web page into a 500 response.
        if conn is not None:
            try:
                conn.rollback()
            except Exception as rollback_exc:
                print(f"⚠️ 活動紀錄失敗 {uid}/{feature}: {exc}; rollback 失敗: {rollback_exc}")
            else:
                print(f"⚠️ 活動紀錄失敗 {uid}/{feature}: {exc}")
        else:
            print(f"⚠️ 活動紀錄連線失敗 {uid}/{feature}: {exc}")
    finally:
        if conn is not None:
            try:
                release_db_connection(conn)
            except Exception as release_exc:
                print(f"⚠️ 活動紀錄釋放連線失敗 {feature}: {release_exc}")

_ACTIVITY_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="activity")


def record_activity_in_background(user_id, feature, action="open", source="web"):
    """網頁開頁的使用紀錄（INSERT＋UPDATE＋COMMIT，約 1.5 秒）不必讓使用者等。"""
    try:
        _ACTIVITY_EXECUTOR.submit(record_activity, user_id, feature, action, source)
    except Exception as exc:
        print(f"⚠️ 活動紀錄排程失敗 {feature}: {type(exc).__name__}")


def _activity_feature_label(feature):
    return FEATURE_LABELS.get(str(feature), str(feature))


def _admin_user_rows(status="all", limit=10, offset=0):
    """回傳管理名單摘要，不讀取或顯示個別持股內容。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        where = ""
        if status == "today":
            where = "WHERE u.last_seen >= CURRENT_DATE"
        elif status == "dormant":
            where = "WHERE u.last_seen < NOW() - INTERVAL '3 days'"
        elif status == "dormant7":
            where = "WHERE u.last_seen < NOW() - INTERVAL '7 days'"
        cur.execute(f"""
            SELECT u.user_id, COALESCE(u.display_name, '(未知)'), u.last_seen,
                   COALESCE(u.last_feature, ''), COALESCE(u.notify, FALSE),
                   COALESCE(u.requested, FALSE), COALESCE(u.anomaly_notify, FALSE),
                   COALESCE(u.anomaly_daily_limit, 5), COALESCE(u.anomaly_cooldown_minutes, 60),
                   COALESCE(u.anomaly_s_bypass_limit, TRUE),
                   COALESCE(u.quiet_hours_enabled, FALSE), COALESCE(u.quiet_start, 23), COALESCE(u.quiet_end, 7),
                   COALESCE(u.activity_count, 0)
            FROM users u {where}
            ORDER BY u.last_seen DESC NULLS LAST, u.user_id
            LIMIT %s OFFSET %s
        """, (int(limit), int(offset)))
        rows = cur.fetchall()
        cur.close()
        return rows
    except Exception as exc:
        print(f"❌ 管理名單查詢失敗：{exc}")
        return []
    finally:
        release_db_connection(conn)


def _admin_recent_features(user_id, days=30, limit=3):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT feature, MAX(occurred_at) AS last_used
            FROM activity_log
            WHERE user_id = %s AND occurred_at >= NOW() - (%s * INTERVAL '1 day')
            GROUP BY feature ORDER BY last_used DESC LIMIT %s
        """, (str(user_id).strip(), int(days), int(limit)))
        rows = cur.fetchall()
        cur.close()
        return [_activity_feature_label(row[0]) for row in rows]
    except Exception as exc:
        print(f"❌ 最近功能查詢失敗：{exc}")
        return []
    finally:
        release_db_connection(conn)


def _admin_recent_features_map(user_ids, days=30, limit=3):
    """一次讀取多位使用者最近功能，避免使用者名單產生 N+1 查詢。"""
    ids = [str(uid).strip() for uid in (user_ids or []) if str(uid).strip()]
    result = {uid: [] for uid in ids}
    if not ids:
        return result
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT user_id, feature, last_used
            FROM (
                SELECT user_id, feature, MAX(occurred_at) AS last_used,
                       ROW_NUMBER() OVER (
                           PARTITION BY user_id ORDER BY MAX(occurred_at) DESC
                       ) AS rn
                FROM activity_log
                WHERE user_id = ANY(%s)
                  AND occurred_at >= NOW() - (%s * INTERVAL '1 day')
                GROUP BY user_id, feature
            ) recent
            WHERE rn <= %s
            ORDER BY user_id, last_used DESC
        """, (ids, int(days), int(limit)))
        for user_id, feature, _last_used in cur.fetchall():
            result.setdefault(str(user_id).strip(), []).append(
                _activity_feature_label(feature))
        cur.close()
        return result
    except Exception as exc:
        print(f"❌ 批次最近功能查詢失敗：{exc}")
        return result
    finally:
        release_db_connection(conn)


def _admin_format_time(value):
    local = as_taiwan_datetime(value)
    if not local:
        return "尚未使用"
    now = taiwan_now()
    if local.date() == now.date():
        return f"今天 {local.strftime('%H:%M')}"
    return local.strftime('%m/%d %H:%M')


def _admin_status(value):
    when = as_taiwan_datetime(value)
    if not when:
        return "⚪ 尚未使用"
    days = (taiwan_now() - when).total_seconds() / 86400
    if days < 1:
        return "🟢 今日使用"
    if days < 3:
        return "🟡 1–2天未使用"
    if days < 7:
        return "🟡 3–6天未使用"
    return "🔴 7天以上未使用"


def build_admin_dashboard_report():
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM users")
        total = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE last_seen >= CURRENT_DATE")
        today = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE last_seen >= CURRENT_DATE - INTERVAL '1 day' AND last_seen < CURRENT_DATE")
        yesterday = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE last_seen < NOW() - INTERVAL '3 days' AND last_seen >= NOW() - INTERVAL '7 days'")
        dormant3 = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE last_seen < NOW() - INTERVAL '7 days'")
        dormant7 = cur.fetchone()[0]
        cur.execute("""
            SELECT feature, COUNT(DISTINCT user_id) AS people, COUNT(*) AS uses
            FROM activity_log WHERE occurred_at >= NOW() - INTERVAL '7 days'
            GROUP BY feature ORDER BY people DESC, uses DESC
        """)
        features = cur.fetchall()
        cur.close()
    except Exception as exc:
        print(f"❌ 管理中心統計失敗：{exc}")
        return "❌ 管理中心暫時無法讀取，請查看 Render Logs。"
    finally:
        release_db_connection(conn)

    lines = ["📊 台股 BOT｜管理中心", "", f"👥 使用者總數　{total} 人",
             f"🟢 今日活躍　　{today} 人", f"📅 昨日活躍　　{yesterday} 人",
             f"🟡 3–6天未使用　{dormant3} 人", f"🔴 7天以上未使用　{dormant7} 人",
             "", "━━━━━━━━━━━━", "", "📱 近 7 天功能使用"]
    feature_map = {feature: (people, uses) for feature, people, uses in features}
    for feature in (
        "premarket", "debrief", "web_entry", "portfolio",
        "leaderboard", "blackhorse", "radar", "trades", "compare"
    ):
        people, uses = feature_map.get(feature, (0, 0))
        lines.append(f"{_activity_feature_label(feature):<6}　{people} 人／{uses} 次")
    lines += ["", "━━━━━━━━━━━━", "", "資料更新：" + taiwan_now().strftime('%m/%d %H:%M')]
    lines += [
        "",
        "⚙️ 修改異常提醒額度：",
        "異常上限 編號 數量",
        "例如：異常上限 3 10 → 第3位改為每天10則",
        "也可輸入「異常上限 3」查看目前額度。",
    ]
    return "\n".join(lines)


def _admin_system_data_status_report():
    """使用者名單上方的資料新鮮度摘要；只讀真實資料，不自行推測事件。"""
    today = taiwan_today()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT MAX(trade_date), COUNT(DISTINCT trade_date)
            FROM inst_history
        """)
        inst_date, inst_days = cur.fetchone()

        cur.execute("""
            SELECT MAX(snapshot_date)
            FROM premarket_snapshots
        """)
        premarket_date = cur.fetchone()[0]

        cur.execute("""
            SELECT COUNT(*)
            FROM premarket_events
            WHERE briefing_date = %s
        """, (today,))
        event_count = cur.fetchone()[0] or 0

        cur.execute("""
            SELECT snapshot_date, COUNT(DISTINCT board)
            FROM leaderboard_rank_snapshots
            GROUP BY snapshot_date
            ORDER BY snapshot_date DESC
            LIMIT 1
        """)
        rank_row = cur.fetchone()
        rank_date, rank_boards = rank_row if rank_row else (None, 0)

        cur.execute("""
            SELECT running, started_at, finished_at, result,
                   progress_stage, progress_index, progress_total
            FROM job_runs
            WHERE name = '每日快照'
        """)
        job_row = cur.fetchone()
        cur.close()
    except Exception as exc:
        print(f"❌ 管理資料狀態查詢失敗：{exc}")
        return "📡 系統資料狀態\n⚠️ 暫時無法讀取，請查看 Render Logs。"
    finally:
        release_db_connection(conn)

    def fmt_date(value):
        return value.strftime("%Y/%m/%d") if value else "尚無資料"

    def premarket_status(value):
        if not value:
            return "⚪ 尚無資料"
        return "✅ 今日已更新" if value == today else "ℹ️ 最近資料"

    def rank_status(value):
        if not value:
            return "⚪ 尚無資料"
        return "✅ 今日已更新" if value == today else "ℹ️ 最近交易日"

    inst_status = "✅ 有資料" if inst_date else "⚪ 尚無資料"

    if not job_row:
        job_text = "⚪ 尚無執行紀錄"
    else:
        running, started_at, finished_at, result, stage, index, total = job_row
        if running:
            progress = f"{stage or '處理中'} {index or 0}"
            if total is not None:
                progress += f"/{total}"
            job_text = f"⏳ 執行中（{progress}）"
        elif result and str(result).startswith("失敗："):
            job_text = f"❌ 失敗：{str(result)[3:][:32]}"
        elif finished_at:
            when = _admin_format_time(finished_at)
            job_text = f"✅ 最後完成：{when}"
        else:
            job_text = "⚪ 尚未完成"

    return "\n".join([
        "📡 系統資料狀態",
        f"法人資料　最新 {fmt_date(inst_date)}（{inst_days or 0} 個交易日）　{inst_status}",
        f"盤前資料　最新 {fmt_date(premarket_date)}　{premarket_status(premarket_date)}",
        f"今日事件　{event_count} 個（以今日盤前顯示日為準）",
        f"排行榜資料　最新 {fmt_date(rank_date)}（{rank_boards or 0} 榜）　{rank_status(rank_date)}",
        f"每日紀錄　{job_text}",
    ])


def build_admin_user_list_report(status="all", limit=10, offset=0):
    rows = _admin_user_rows(status=status, limit=limit, offset=offset)
    labels = {"all": "使用者名單", "today": "今日活躍", "dormant": "沉睡使用者", "dormant7": "7天以上未使用"}
    lines = [f"👥 {labels.get(status, '使用者名單')}", "─" * 14]
    if status == "all":
        lines += ["", _admin_system_data_status_report(), "", "─" * 14]
    if not rows:
        lines.append("目前沒有符合條件的使用者。")
        return "\n".join(lines)
    recent_features = _admin_recent_features_map([row[0] for row in rows])
    for i, (uid, name, last_seen, last_feature, notify, requested, anomaly_notify, anomaly_limit, anomaly_cooldown, anomaly_bypass, quiet_enabled, quiet_start, quiet_end, count) in enumerate(rows, offset + 1):
        features = recent_features.get(str(uid).strip(), [])
        masked = f"{uid[:4]}••••{uid[-4:]}" if len(uid) > 8 else uid
        push_state = ("🔔 盤前推播：開啟" if notify else
                      "📮 盤前推播：申請中，待管理者開通" if requested else
                      "🔕 盤前推播：關閉")
        lines += [f"{i}. {name}", f"   {_admin_status(last_seen)}",
                  f"   最後使用：{_admin_format_time(last_seen)}",
                  f"   最近使用：{'／'.join(features) if features else _activity_feature_label(last_feature) if last_feature else '—'}",
                  f"   {push_state}",
                  f"   {'⚡ 異常提醒：開啟' if anomaly_notify else '▫️ 異常提醒：關閉'}",
                  f"   異常額度：{anomaly_limit} 則/日｜冷卻 {anomaly_cooldown} 分鐘｜S級{'可突破' if anomaly_bypass else '不突破'}",
                  f"   {'🔕 靜音：' + f'{int(quiet_start):02d}:00～{int(quiet_end):02d}:00' if quiet_enabled else '🔔 靜音：關閉'}",
                  f"   LINE：{masked}"]
    if status == "all":
        lines += ["", "─" * 14,
                  "每日推播：開通 3／停用 3",
                  "異常提醒：異常開 3／異常關 3"]
    return "\n".join(lines)


def build_admin_churn_report():
    rows = _admin_user_rows(status="dormant", limit=50, offset=0)
    rows = [row for row in rows if row[2]]
    if not rows:
        return "⚠️ 可能流失使用者\n\n目前沒有 3 天以上未使用的使用者。"
    groups = {"3–6天未使用": [], "7天以上未使用": []}
    now = taiwan_now()
    for row in rows:
        when = as_taiwan_datetime(row[2])
        if not when:
            continue
        days = (now - when).total_seconds() / 86400
        group = "7天以上未使用" if days >= 7 else "3–6天未使用"
        groups[group].append(row)
    lines = ["⚠️ 可能流失使用者", "", f"目前 3 天以上未回來：{len(rows)} 人"]
    for label, group in groups.items():
        if not group:
            continue
        lines += ["", ("🔴 " if label.startswith("7") else "🟡 ") + label]
        for row in group[:10]:
            features = _admin_recent_features(row[0], days=30, limit=2)
            lines.append(f"・{row[1]}　最後使用：{_admin_format_time(row[2])}　最近：{'／'.join(features) if features else '—'}")
    lines += ["", "📌 此名單代表長時間未使用，不代表確定流失。"]
    return "\n".join(lines)


def is_admin(user_id):
    """
    管理者由環境變數 ADMIN_USER_ID 指定，多位管理者用逗號分隔，例如：
    ADMIN_USER_ID=Uaaa...,Ubbb...
    未設定時沒有人是管理者，管理指令對所有人都無效。
    """
    raw = os.environ.get("ADMIN_USER_ID", "")
    admins = {a.strip() for a in raw.split(",") if a.strip()}
    return str(user_id).strip() in admins if admins else False


def set_push_flags(user_id, notify=None, requested=None, anomaly_notify=None, anomaly_daily_limit=None, anomaly_cooldown_minutes=None, anomaly_s_bypass_limit=None, quiet_hours_enabled=None, quiet_start=None, quiet_end=None):
    """在同一個 transaction 更新每日推播、申請狀態與異常提醒設定。"""
    fields, values = [], []
    if notify is not None:
        fields.append("notify = %s")
        values.append(bool(notify))
    if requested is not None:
        fields.append("requested = %s")
        values.append(bool(requested))
    if anomaly_notify is not None:
        fields.append("anomaly_notify = %s")
        values.append(bool(anomaly_notify))
    if anomaly_daily_limit is not None:
        fields.append("anomaly_daily_limit = %s")
        values.append(max(0, min(50, int(anomaly_daily_limit))))
    if anomaly_cooldown_minutes is not None:
        fields.append("anomaly_cooldown_minutes = %s")
        values.append(max(0, min(1440, int(anomaly_cooldown_minutes))))
    if anomaly_s_bypass_limit is not None:
        fields.append("anomaly_s_bypass_limit = %s")
        values.append(bool(anomaly_s_bypass_limit))
    if quiet_hours_enabled is not None:
        fields.append("quiet_hours_enabled = %s")
        values.append(bool(quiet_hours_enabled))
    if quiet_start is not None:
        fields.append("quiet_start = %s")
        values.append(max(0, min(23, int(quiet_start))))
    if quiet_end is not None:
        fields.append("quiet_end = %s")
        values.append(max(0, min(23, int(quiet_end))))
    if not fields:
        return False
    values.append(str(user_id).strip())
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            f"UPDATE users SET {', '.join(fields)} WHERE user_id = %s",
            values)
        changed = cursor.rowcount == 1
        conn.commit()
        cursor.close()
        return changed
    except Exception as e:
        conn.rollback()
        print(f"❌ 更新推播狀態錯誤: {e}")
        return False
    finally:
        release_db_connection(conn)


def set_requested(user_id, flag=True):
    return set_push_flags(user_id, requested=flag)


def list_users():
    """
    回傳所有使用者，順序與管理者看到的名單一致，
    這樣「開通 N／停用 N」的編號才不會對錯人。
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT user_id, COALESCE(display_name, '(未知)'),
                   COALESCE(notify, FALSE), COALESCE(requested, FALSE),
                   COALESCE(anomaly_notify, FALSE), COALESCE(anomaly_daily_limit, 5),
                   COALESCE(anomaly_cooldown_minutes, 60), COALESCE(anomaly_s_bypass_limit, TRUE)
            FROM users ORDER BY last_seen DESC NULLS LAST, user_id
        """)
        rows = cursor.fetchall()
        cursor.close()
        return rows
    except Exception as e:
        print(f"❌ 讀取使用者名單錯誤: {e}")
        return []
    finally:
        release_db_connection(conn)


def set_notify(user_id, flag: bool):
    return set_push_flags(user_id, notify=flag)


def get_notify_users():
    """每日推播名單：管理員開通的 LINE 名單，加上自己在 App 開啟「每日簡報」的人。

    App 那一半只收有推播訂閱的人，而且他們的通知只走 App（見 _web_push_line_too），
    所以不會占用 LINE 額度，也不受 PUSH_MAX_USERS 限制（見 _apply_line_push_quota）。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT user_id FROM users WHERE notify = TRUE
            UNION
            SELECT p.user_id FROM web_push_prefs p
             WHERE p.daily AND EXISTS (SELECT 1 FROM web_push_subscriptions s WHERE s.user_id = p.user_id)
            ORDER BY 1
        """)
        ids = [row[0] for row in cursor.fetchall()]
        cursor.close()
        return ids
    except Exception as e:
        # App 名單查不到時，至少讓原本的 LINE 名單照常推播。
        print(f"⚠️ 讀取 App 通知名單失敗，改用 LINE 名單: {type(e).__name__}")
        try:
            conn.rollback()
            cursor = conn.cursor()
            cursor.execute("SELECT user_id FROM users WHERE notify = TRUE")
            ids = [row[0] for row in cursor.fetchall()]
            cursor.close()
            return ids
        except Exception as e2:
            print(f"❌ 讀取通知名單錯誤: {e2}")
            return []
    finally:
        release_db_connection(conn)


def get_quiet_hours(user_id):
    """回傳 (enabled, start_hour, end_hour)。跨午夜區間例如 23→07。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT COALESCE(quiet_hours_enabled,FALSE), COALESCE(quiet_start,23), COALESCE(quiet_end,7)
                      FROM users WHERE user_id=%s""", (str(user_id),))
        row = cur.fetchone()
        cur.close()
        return row or (False, 23, 7)
    except Exception as exc:
        print(f"⚠️ 讀取靜音時段失敗 {user_id}: {exc}")
        return (False, 23, 7)
    finally:
        release_db_connection(conn)


def is_user_quiet_hours(user_id, now=None):
    enabled, start, end = get_quiet_hours(user_id)
    if not enabled:
        return False
    try:
        hour = (now or taiwan_now()).hour
        start, end = int(start), int(end)
    except Exception:
        return False
    if start == end:
        return True
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def format_quiet_hours(user_id):
    enabled, start, end = get_quiet_hours(user_id)
    return f"🔕 靜音：{'開啟' if enabled else '關閉'}｜{int(start):02d}:00～{int(end):02d}:00"


def get_anomaly_notify_users():
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        # LINE 名單照舊；另外加上在 App 開啟「持股異常」且有推播訂閱的人（只走 App）。
        cursor.execute("""
            SELECT u.user_id FROM users u
             WHERE COALESCE(u.anomaly_notify, FALSE) = TRUE
                OR EXISTS (SELECT 1 FROM web_push_prefs p
                            WHERE p.user_id = u.user_id AND p.anomaly
                              AND EXISTS (SELECT 1 FROM web_push_subscriptions s
                                           WHERE s.user_id = p.user_id))
             ORDER BY u.last_seen DESC NULLS LAST, u.user_id""")
        ids = [row[0] for row in cursor.fetchall()]
        cursor.close()
        return ids
    except Exception as e:
        print(f"⚠️ 讀取 App 異常提醒名單失敗，改用 LINE 名單: {type(e).__name__}")
        try:
            conn.rollback()
            cursor = conn.cursor()
            cursor.execute("""SELECT user_id FROM users WHERE COALESCE(anomaly_notify, FALSE) = TRUE
                               ORDER BY last_seen DESC NULLS LAST, user_id""")
            ids = [row[0] for row in cursor.fetchall()]
            cursor.close()
            return ids
        except Exception as e2:
            print(f"❌ 讀取異常提醒名單錯誤: {e2}")
            return []
    finally:
        release_db_connection(conn)


def get_anomaly_user_settings(user_id):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT COALESCE(anomaly_daily_limit,5), COALESCE(anomaly_cooldown_minutes,60),
                           COALESCE(anomaly_s_bypass_limit,TRUE)
                      FROM users WHERE user_id=%s""", (str(user_id),))
        row = cur.fetchone()
        cur.close()
        return row or (5, 60, True)
    except Exception as exc:
        print(f"⚠️ 讀取異常提醒設定失敗 {user_id}: {exc}")
        return (5, 60, True)
    finally:
        release_db_connection(conn)


def _alert_holdings(uids):
    """{使用者: {代號: 平均成本}}；今天才買的成本給 None，不會剛買就說從賺變賠。"""
    out = {str(uid): {} for uid in uids}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT user_id, code, SUM(shares * cost) / SUM(shares), BOOL_OR(bought_on >= %s)
                       FROM positions WHERE user_id = ANY(%s) AND shares > 0 GROUP BY user_id, code""", (taiwan_today(), list(out)))
        for uid, code, cost, fresh in cur.fetchall():
            out[str(uid)][str(code).strip()] = None if fresh or not cost else float(cost)
        conn.rollback()
        cur.close()
    finally:
        release_db_connection(conn)
    return out


def _alert_lines(codes, ttl, day):
    """今天的盤中走勢，一次一批抓完；還停在前一個交易日的不算。"""
    import position_intraday
    codes, markets, lines = sorted(codes), get_market_map() or {}, {}
    for start in range(0, len(codes), position_intraday.MAX_CODES):
        lines.update(position_intraday.lines(codes[start:start + position_intraday.MAX_CODES], markets, ttl))
    return {code: line for code, line in lines.items() if line["day"] == day.isoformat()}

_ALERT_LEVELS = {"day": None, "levels": {}}


def _alert_history(day):
    """{使用者: ({最近講過的 key: 最後一次是哪天}, 今天幾則)}；同一則的 key 寫入時間相同。"""
    import stock_alerts
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT user_id, ARRAY_AGG(event_key ORDER BY snapshot_date), ARRAY_AGG(snapshot_date ORDER BY snapshot_date), COUNT(DISTINCT sent_at) FILTER (WHERE snapshot_date=%s)
                       FROM line_anomaly_sent WHERE snapshot_date > %s AND LEFT(event_key, 6) = 'level_' GROUP BY user_id""",
                    (day, day - timedelta(days=stock_alerts.QUIET_DAYS)))
        found = {str(uid): (dict(zip(keys, days)), int(count)) for uid, keys, days, count in cur.fetchall()}
        conn.rollback()
        cur.close()
        return found
    finally:
        release_db_connection(conn)


def _mark_alert(day, user_id, keys):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""INSERT INTO line_anomaly_sent(snapshot_date, user_id, event_key)
                       SELECT %s, %s, UNNEST(%s) ON CONFLICT DO NOTHING""", (day, str(user_id), list(keys)))
        conn.commit()
        cur.close()
    finally:
        release_db_connection(conn)


def _stock_name_for_digest(code, fallback=None):
    try:
        name = stock_display_name(str(code), fallback=fallback or str(code))
        return str(name or fallback or code).strip()
    except Exception:
        return str(fallback or code).strip()

_ALERT_LOCK = threading.Lock()

# ── 自選股分類 ──
# 只有三種，不開放自由輸入：LINE 是純文字介面，自由標籤很容易打錯字，
# 最後變成「長期」「長線」「長綫」三個實際上同一件事的分類。
WATCHLIST_TAGS = ["長線", "短線", "觀察"]

TAG_ALIASES = {
    "長線": "長線", "長期": "長線", "長": "長線", "存股": "長線",
    "短線": "短線", "短期": "短線", "短": "短線", "波段": "短線",
    "觀察": "觀察", "看": "觀察", "追蹤": "觀察", "觀": "觀察",
}

TAG_ICONS = {"長線": "🌱", "短線": "⚡", "觀察": "👀"}


def normalize_tag(raw):
    """把使用者輸入的分類字樣轉成標準值；認不出來就回 None（歸為未分類）。"""
    t = str(raw or "").strip()
    return TAG_ALIASES.get(t)


def add_watchlist_db(user_id, code, tag=None):
    """
    新增或更新自選股。已存在時只更新分類——
    使用者重打一次「加 2330 長線」的意思顯然是要改分類，不是要被告知重複。
    tag 為 None 時保留原本的分類，不會把既有分類洗掉。
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO watchlists (user_id, code, tag) VALUES (%s, %s, %s)
            ON CONFLICT (user_id, code) DO UPDATE SET
                tag = COALESCE(EXCLUDED.tag, watchlists.tag)
            """,
            (str(user_id).strip(), str(code).strip(), tag)
        )
        conn.commit()
        cursor.close()
        return True
    except Exception as e:
        conn.rollback()
        print(f"❌ 寫入自選股錯誤: {e}")
        return False
    finally:
        release_db_connection(conn)


def set_watchlist_tag(user_id, code, tag):
    """只改分類，不新增。回傳是否真的有這檔可改。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE watchlists SET tag = %s WHERE user_id = %s AND code = %s",
            (tag, str(user_id).strip(), str(code).strip())
        )
        changed = cursor.rowcount
        conn.commit()
        cursor.close()
        return changed > 0
    except Exception as e:
        conn.rollback()
        print(f"❌ 更新自選股分類錯誤: {e}")
        return False
    finally:
        release_db_connection(conn)


def get_watchlist_tags(user_id):
    """回傳 {code: tag}，未分類的 tag 為 None。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT code, tag FROM watchlists WHERE user_id = %s",
                       (str(user_id).strip(),))
        rows = cursor.fetchall()
        cursor.close()
        return {r[0]: r[1] for r in rows}
    except Exception as e:
        print(f"❌ 讀取自選股分類錯誤: {e}")
        return {}
    finally:
        release_db_connection(conn)


def remove_watchlist_db(user_id, code):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM watchlists WHERE user_id = %s AND code = %s",
            (str(user_id).strip(), str(code).strip())
        )
        conn.commit()
        cursor.close()
        return True
    except Exception as e:
        conn.rollback()
        print(f"❌ 刪除自選股錯誤: {e}")
        return False
    finally:
        release_db_connection(conn)


def get_user_watchlist(user_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT code FROM watchlists WHERE user_id = %s", (str(user_id).strip(),))
        codes = [row[0] for row in cursor.fetchall()]
        cursor.close()
        return codes
    except Exception as e:
        print(f"❌ 讀取自選股錯誤: {e}")
        return []
    finally:
        release_db_connection(conn)

WEB_SESSION_DAYS = 180  # 網頁登入權杖有效 180 天；有效使用期間會自動續期

_WEB_SESSION_CACHE = {}

_WEB_SESSION_CACHE_LOCK = threading.RLock()

_WEB_SESSION_CACHE_TTL = 90.0

_WEB_SESSION_CACHE_MAX = 4096


def _cache_web_session(token, user_id):
    if not token or not user_id:
        return
    with _WEB_SESSION_CACHE_LOCK:
        _WEB_SESSION_CACHE[str(token)] = (time.monotonic(), str(user_id).strip())
        if len(_WEB_SESSION_CACHE) > _WEB_SESSION_CACHE_MAX:
            old = sorted(_WEB_SESSION_CACHE.items(), key=lambda item: item[1][0])[:512]
            for key, _value in old:
                _WEB_SESSION_CACHE.pop(key, None)


def _web_csrf_secret():
    """CSRF 簽章金鑰；正式環境建議設定 WEB_CSRF_SECRET。"""
    return (os.environ.get("WEB_CSRF_SECRET")
            or os.environ.get("CRON_SECRET")
            or "change-this-web-csrf-secret")


def _web_csrf_user_signature(user_id):
    """由已驗證的使用者 ID 派生 CSRF 簽章，不受 iOS/LINE URL 與 Cookie 差異影響。"""
    uid = str(user_id or "").strip()
    if not uid:
        return ""
    message = ("web-csrf-user-v2:" + uid).encode("utf-8")
    return hmac.new(_web_csrf_secret().encode("utf-8"), message, hashlib.sha256).hexdigest()


def current_web_csrf_token():
    """新版 token 綁定已登入帳號，舊表單仍由 valid_web_csrf 的相容路徑驗證。"""
    try:
        uid = str(current_web_user() or "").strip()
    except Exception:
        uid = ""
    return _web_csrf_user_signature(uid)


def csrf_hidden_input():
    # 新版簽章綁定已驗證的 user_id；附帶 bearer token 只供舊版表單過渡驗證。
    auth_token = str(request.args.get("t") or request.cookies.get("stockbot_token") or "").strip()
    token = current_web_csrf_token()
    if not token:
        return ""
    hidden = f'<input type="hidden" name="csrf_token" value="{html.escape(token, quote=True)}">'
    if auth_token:
        hidden += f'<input type="hidden" name="csrf_auth_token" value="{html.escape(auth_token, quote=True)}">'
    return hidden


def inject_csrf_inputs(markup):
    """替所有已登入的 POST 表單加 hidden CSRF 欄位。"""
    if not markup or not current_web_csrf_token():
        return markup
    hidden = csrf_hidden_input()
    pattern = r'(<form\b[^>]*\bmethod=["\']post["\'][^>]*>)'
    return re.sub(pattern, lambda m: m.group(1) + hidden, markup,
                  flags=re.IGNORECASE)


def valid_web_csrf(user_id=None):
    """Validate a user-bound CSRF signature, with safe token-bound legacy fallback."""
    supplied = str(request.form.get("csrf_token", "") or "").strip()
    if not supplied:
        return False
    active_uid = str(user_id or current_web_user() or "").strip()
    if not active_uid:
        return False
    # Preferred v2 token survives iOS Safari / LINE WebView changing whether ?t or
    # the same session token cookie is present on the POST.
    expected_user = _web_csrf_user_signature(active_uid)
    if expected_user and hmac.compare_digest(expected_user, supplied):
        return True
    # Backward compatibility: forms already open in users' browsers still submit
    # the old token-bound signature, but only when that token resolves to this user.
    candidates = []
    for candidate in (request.form.get("csrf_auth_token"), request.args.get("t"),
                      request.cookies.get("stockbot_token")):
        candidate = str(candidate or "").strip()
        if candidate and candidate not in candidates:
            candidates.append(candidate)
    secret = _web_csrf_secret().encode("utf-8")
    for candidate in candidates:
        if str(resolve_web_token(candidate) or "").strip() != active_uid:
            continue
        legacy = hmac.new(secret, candidate.encode("utf-8"), hashlib.sha256).hexdigest()
        if hmac.compare_digest(legacy, supplied):
            return True
    return False


def safe_html_text(value):
    return html.escape(str(value or ""), quote=True)

_WEB_TOKEN_HASH_PREFIX = "h:"


def _web_token_key(token):
    """資料庫只存權杖的 SHA-256；資料庫或備份外洩時，拿到的值無法直接登入。"""
    return _WEB_TOKEN_HASH_PREFIX + hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def _web_token_lookup_keys(token):
    """查詢用的鍵：雜湊值，加上尚未轉換的舊明文列。

    權杖由 token_urlsafe 產生，不會含「:」。含「:」的輸入不拿去比對明文欄位，
    否則拿到資料庫雜湊值的人可以直接把雜湊值當權杖用。"""
    token = str(token or "").strip()
    if not token:
        return ()
    if ":" in token:
        return (_web_token_key(token),)
    return (_web_token_key(token), token)


def _hash_legacy_web_sessions():
    """把舊的明文權杖列一次轉成雜湊；重複執行沒有影響。"""
    if not os.environ.get("DATABASE_URL"):
        return 0
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE web_sessions
            SET token = %s || encode(sha256(convert_to(token, 'UTF8')), 'hex')
            WHERE token NOT LIKE %s
            """,
            (_WEB_TOKEN_HASH_PREFIX, _WEB_TOKEN_HASH_PREFIX + "%"),
        )
        converted = cursor.rowcount
        conn.commit()
        cursor.close()
        if converted:
            print(f"🔐 已把 {converted} 筆網頁登入權杖改存雜湊", flush=True)
        return converted
    except Exception as exc:
        print(f"⚠️ 網頁登入權杖改存雜湊失敗: {type(exc).__name__}", flush=True)
        try:
            if conn is not None:
                conn.rollback()
        except Exception:
            pass
        return 0
    finally:
        if conn is not None:
            release_db_connection(conn)


def create_web_token(user_id):
    """產生一次性登入連結用的權杖。舊權杖不刪除，讓使用者可以多裝置同時登入。"""
    token = secrets.token_urlsafe(24)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO web_sessions (token, user_id, expires_at)
            VALUES (%s, %s, NOW() + INTERVAL '%s days')
            """,
            (_web_token_key(token), str(user_id).strip(), WEB_SESSION_DAYS),
        )
        conn.commit()
        cursor.close()
        return token
    except Exception as e:
        conn.rollback()
        print(f"❌ 建立網頁權杖失敗: {e}")
        return None
    finally:
        release_db_connection(conn)


def resolve_web_token(token):
    """驗證權杖並回傳 user_id；過期或不存在回傳 None。

    Render／Supabase pooler 偶爾會把閒置 TLS 連線切斷；遇到 bad record
    mac 時關閉該連線並只重試一次，避免把壞連線留給下一個請求。
    """
    if not token:
        return None
    now_mono = time.monotonic()
    with _WEB_SESSION_CACHE_LOCK:
        cached_session = _WEB_SESSION_CACHE.get(str(token))
        if cached_session and now_mono - cached_session[0] < _WEB_SESSION_CACHE_TTL:
            return cached_session[1]
        if cached_session:
            _WEB_SESSION_CACHE.pop(str(token), None)
    lookup_keys = _web_token_lookup_keys(token)
    if not lookup_keys:
        return None
    token_key = lookup_keys[0]
    for attempt in range(2):
        conn = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT token, user_id, expires_at FROM web_sessions "
                "WHERE token = ANY(%s) AND expires_at > NOW() "
                "ORDER BY (token = %s) DESC LIMIT 1",
                (list(lookup_keys), token_key),
            )
            row = cursor.fetchone()
            # 有效使用者不需要重新登入：只要最近有使用網頁，就把權杖
            # 自動往後延長。這不是密碼登入，而是沿用 LINE 發出的
            # 一次性登入連結所建立的長期 session。
            if row:
                stored_key, user_id, expires_at = row
                if stored_key != token_key:
                    # 舊明文列：第一次用到時就地改存雜湊。
                    try:
                        cursor.execute(
                            "UPDATE web_sessions SET token = %s WHERE token = %s",
                            (token_key, stored_key),
                        )
                        conn.commit()
                    except Exception:
                        conn.rollback()
                # 大多數登入權杖仍有數月效期，無須每個網頁/API 請求都再送一次 UPDATE。
                # 只有即將進入 45 天內時才續期，節省一次遠端 DB round-trip。
                needs_refresh = True
                try:
                    expiry = expires_at
                    if expiry and getattr(expiry, "tzinfo", None) is None:
                        expiry = expiry.replace(tzinfo=timezone.utc)
                    needs_refresh = (not expiry or
                                     expiry <= datetime.now(timezone.utc) + timedelta(days=45))
                except Exception:
                    needs_refresh = True
                if needs_refresh:
                    try:
                        cursor.execute(
                            """
                            UPDATE web_sessions
                            SET expires_at = NOW() + INTERVAL '%s days'
                            WHERE token = ANY(%s)
                              AND expires_at > NOW()
                              AND expires_at < NOW() + INTERVAL '45 days'
                            """,
                            (WEB_SESSION_DAYS, list(lookup_keys)),
                        )
                        conn.commit()
                    except Exception:
                        conn.rollback()
                else:
                    # SELECT 開啟的唯讀交易在連線放回 pool 前明確結束。
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                cursor.close()
                release_db_connection(conn)
                conn = None
                _cache_web_session(token, user_id)
                return user_id
            with _WEB_SESSION_CACHE_LOCK:
                _WEB_SESSION_CACHE.pop(str(token), None)
            cursor.close()
            release_db_connection(conn)
            conn = None
            return None
        except Exception as e:
            print(f"❌ 驗證網頁權杖失敗（第 {attempt + 1} 次）: {e}")
            # SSL／連線例外後不要把壞連線放回 pool；下一次從 pool
            # 借用新連線再試一次。這裡不把例外內容回傳給使用者。
            if conn is not None:
                try:
                    connection_pool.putconn(conn, close=True)
                    conn = None
                except Exception:
                    pass
            if attempt == 0:
                continue
            return None
        finally:
            if conn is not None:
                release_db_connection(conn)
    return None


def _revoke_web_token(token):
    """登出時讓這個瀏覽器的權杖在資料庫失效，舊網址或外洩的權杖也無法再登入。"""
    token = str(token or "").strip()
    if not token:
        return False
    with _WEB_SESSION_CACHE_LOCK:
        _WEB_SESSION_CACHE.pop(token, None)
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM web_sessions WHERE token = ANY(%s)",
                       (list(_web_token_lookup_keys(token)),))
        conn.commit()
        cursor.close()
        return True
    except Exception as exc:
        print(f"⚠️ 登出時撤銷網頁權杖失敗: {type(exc).__name__}")
        try:
            if conn is not None:
                conn.rollback()
        except Exception:
            pass
        return False
    finally:
        if conn is not None:
            release_db_connection(conn)

# 這個時間以前發出的登入連結，可能曾被貼在群組裡，不能再從網址登入。
# 連結和瀏覽器的登入是同一把權杖，所以不刪資料：cookie 裡的照用，沒有人會被登出。
_LINK_LOGIN_SINCE = "2026-12-26 23:45:00+08"

_LINK_AGE_CACHE = {}


def _is_retired_link(token):
    """網址帶來的權杖是不是太舊、而且不是這個瀏覽器自己正在用的那一把。"""
    token = str(token or "").strip()
    if not token or token == request.cookies.get("stockbot_token"):
        return False
    keys = _web_token_lookup_keys(token)
    if keys[0] in _LINK_AGE_CACHE:
        return _LINK_AGE_CACHE[keys[0]]
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT created_at < %s::timestamptz FROM web_sessions WHERE token = ANY(%s) LIMIT 1",
                       (_LINK_LOGIN_SINCE, list(keys)))
        row = cursor.fetchone()
        conn.rollback()
        cursor.close()
    except Exception as exc:
        print(f"⚠️ 查登入連結時間失敗: {type(exc).__name__}")
        return True  # 查不到就先不讓網址登入，下次再查；cookie 不受影響
    finally:
        if conn is not None:
            release_db_connection(conn)
    if not row:
        return False  # 沒有這把權杖，後面本來就不會放行
    if len(_LINK_AGE_CACHE) > 4096:
        _LINK_AGE_CACHE.clear()
    _LINK_AGE_CACHE[keys[0]] = row[0] is not False
    return _LINK_AGE_CACHE[keys[0]]


def current_web_user():
    """從網址參數或 cookie 取得目前登入者。網址參數優先，方便換裝置。"""
    return resolve_web_token(request.args.get("t") or request.cookies.get("stockbot_token"))


def preserve_web_token(markup):
    """Kept for callers; session tokens are no longer copied into page links.

    Links used to get ?t=<token> appended (even when the token came from the
    HttpOnly cookie), which leaked it into URLs, history and access logs.
    """
    return markup

_web_preload_lock = threading.Lock()

WEB_PRELOAD_PATHS = {"/web/positions", "/web/leaderboard", "/web/more", "/web/workbench"}


def _is_web_preload():
    if (request.method != "GET" or request.args.get("fragment") != "1"
            or request.headers.get("X-StockBot-Preload") != "1"):
        return False
    if request.path == "/web/api/workbench/source":
        return request.args.get("source") == "雷達" and set(request.args) <= {"fragment", "t", "source"}
    return (request.path in WEB_PRELOAD_PATHS) and set(request.args) <= {"fragment", "t"}
