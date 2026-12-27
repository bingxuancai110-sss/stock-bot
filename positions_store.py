"""讀取與合併持股。"""
import demo_mode
import time
from datetime import date
from db_core import get_db_connection, release_db_connection


# ── 持股 CRUD ──
class PositionsDataUnavailable(RuntimeError):
    """持股資料庫讀取失敗；不可把連線錯誤偽裝成零持股。"""


def get_positions(user_id):
    if str(user_id).strip() == demo_mode.UID:
        return demo_mode.positions()
    last_error = None
    for attempt in range(2):
        conn = None
        cursor = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, code, shares, cost, bought_on, note, created_at
                FROM positions WHERE user_id = %s AND COALESCE(shares, 0) > 0 ORDER BY id
                """,
                (str(user_id).strip(),),
            )
            rows = cursor.fetchall()
            return [
                {"id": r[0], "code": r[1], "shares": r[2], "cost": r[3],
                 "bought_on": r[4], "note": r[5], "created_at": r[6]}
                for r in rows
            ]
        except Exception as exc:
            last_error = exc
            print(
                "❌ 讀取持股失敗（第 %s/2 次，%s）；不回傳空持股。" %
                (attempt + 1, type(exc).__name__), flush=True)
            if attempt == 0:
                time.sleep(0.2)
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    pass
            if conn is not None:
                release_db_connection(conn)
    raise PositionsDataUnavailable("持股查詢連線連續失敗") from last_error


def merge_positions(positions):
    """
    同一檔股票的多筆進場合併成一列顯示，成本用加權平均。
    資料庫仍保留每一筆原始紀錄——之後要分析「是否在虧損時加碼」
    需要知道每次進場的時間與價位，合併掉就永遠算不出來了。
    回傳每組另附 lots（原始明細），供展開檢視與刪除。
    """
    grouped = {}
    for p in positions:
        # 防禦性過濾：歷史版本若留下 0 股 lot，不應再出現在目前持股。
        try:
            if int(p.get("shares") or 0) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        g = grouped.setdefault(p["code"], {
            "code": p["code"], "shares": 0, "cost_total": 0.0, "lots": []})
        g["shares"] += p["shares"]
        g["cost_total"] += p["cost"] * p["shares"]
        g["lots"].append(p)

    merged = []
    for g in grouped.values():
        dates = [l["bought_on"] for l in g["lots"] if l["bought_on"]]
        merged.append({
            "code": g["code"],
            "shares": g["shares"],
            "cost": g["cost_total"] / g["shares"] if g["shares"] else 0.0,
            "bought_on": min(dates) if dates else None,   # 以最早一筆算持有天數
            "lots": sorted(g["lots"], key=lambda x: (x["bought_on"] or date.min)),
        })
    return merged
