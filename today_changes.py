"""今日變化：美股指數、支撐壓力說明、訊號狀態。"""
from datetime import date, datetime
from db_core import get_db_connection, release_db_connection
from shared_snapshots import _load_shared_data_snapshot
from tw_calendar import taiwan_today



def _jsonable(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _format_level_price(value):
    """格式化支撐／壓力價位；缺值保留為待確認，不補零。"""
    if value is None:
        return "未保存有效參考"
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return "資料待確認"


def _level_score_label(score):
    """把內部位階分數翻成人話，避免首頁直接丟 8→11 給一般使用者。"""
    try:
        value = float(score)
    except (TypeError, ValueError):
        return "資料待確認"
    if value <= 3:
        return "弱勢"
    if value <= 6:
        return "偏弱"
    if value <= 9:
        return "中性"
    if value <= 12:
        return "偏強"
    return "強勢"

US_INDEX_SNAPSHOT_KEY = "us_indices"


def get_us_indices_override():
    """
    取回最近一次單獨更新的美股指數；沒有就回空字典，
    呼叫端會沿用盤前快照裡的舊值（至少還有東西可看）。
    """
    try:
        snap = _load_shared_data_snapshot(US_INDEX_SNAPSHOT_KEY)
        if not snap:
            return {}
        payload = snap.get("payload") if isinstance(snap, dict) else None
        data = payload if isinstance(payload, dict) else snap
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        print(f"⚠️ 讀取美股指數快照失敗: {exc}")
        return {}


def _premarket_display_date(display_date=None):
    """取得盤前資料的顯示日；週末優先找下一批，找不到就回退最近交易日批次。"""
    requested = display_date or taiwan_today()
    if requested.weekday() < 5:
        return requested
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        # 週末若已建立下週盤前批次，優先使用其 briefing_date。
        cur.execute("""
            SELECT MIN(briefing_date)
            FROM premarket_snapshots
            WHERE briefing_date >= %s
        """, (requested,))
        row = cur.fetchone()
        if not row or not row[0]:
            cur.execute("""
                SELECT MIN(briefing_date)
                FROM premarket_events
                WHERE briefing_date >= %s
            """, (requested,))
            row = cur.fetchone()
        if row and row[0]:
            return row[0]

        # 若 briefing_date 尚未補齊或下一批尚未建立，改用最近一筆
        # 已存在的交易日資料；不能因為週末查不到下一批就退回空快照。
        cur.execute("""
            SELECT briefing_date
            FROM premarket_snapshots
            WHERE snapshot_date <= %s
            ORDER BY snapshot_date DESC
            LIMIT 1
        """, (requested,))
        row = cur.fetchone()
        if not row or not row[0]:
            cur.execute("""
                SELECT briefing_date
                FROM premarket_events
                WHERE snapshot_date <= %s
                ORDER BY snapshot_date DESC
                LIMIT 1
            """, (requested,))
            row = cur.fetchone()
        return row[0] if row and row[0] else requested
    finally:
        release_db_connection(conn)


def _daily_signal_state(snapshot, timeline):
    events = (timeline.get("new", []) + timeline.get("ongoing", []))
    if not snapshot:
        return {"kind": "not_updated", "title": "今天的盤前整理還沒出來",
                "detail": "還在整理，晚一點再回來看就可以。"}
    if not snapshot.get("previous_trade_date"):
        return {"kind": "baseline", "title": "已建立今日基準資料",
                "detail": "從下一個有效交易日開始顯示排名、分數與法人方向變化。"}
    if not events:
        return {"kind": "quiet", "title": "今日市場訊號偏少",
                "detail": "已完成前一交易日比較，目前沒有達到事件規則的變化。"}
    return {"kind": "events", "title": "今日有新的市場變化",
            "detail": f"已偵測 {len(events)} 個變化，首頁顯示優先級最高的 3 個。"}
