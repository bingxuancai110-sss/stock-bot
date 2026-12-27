"""一次性補齊缺漏月份的月營收 (公開資訊觀測站 2025/12～2026/06 與 2025/10～11)。

資料附在 data/revenue_backfill.csv.gz (用 revenue_parser 解析官方報表後存下)。
只新增沒有的列，不改任何既有資料；某個月份已經齊了就跳過。
"""
import csv
import gzip
from pathlib import Path

from psycopg2.extras import execute_values

from db_core import get_db_connection, release_db_connection

DATA = Path(__file__).with_name("data") / "revenue_backfill.csv.gz"
COMPLETE = 1000   # 一個月超過這麼多檔就當作已經有了


def load_rows(path=DATA):
    """{期別: [(代號, 期別, 年增, 累計年增, 月增, 月營收)]}"""
    out = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for period, code, yoy, cum, mom, month in csv.reader(handle):
            values = [float(v) if v else None for v in (yoy, cum, mom, month)]
            out.setdefault(period, []).append((code, period, *values))
    return out


def backfill_revenue_history():
    conn = None
    try:
        data = load_rows()
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT period, COUNT(*) FROM revenue_history WHERE period = ANY(%s) GROUP BY period",
                        (list(data),))
            have = dict(cur.fetchall())
            for period in sorted(data):
                if have.get(period, 0) >= COMPLETE:
                    continue
                execute_values(cur, """INSERT INTO revenue_history
                    (code, period, yoy_pct, cum_yoy_pct, mom_pct, month_revenue)
                    VALUES %s ON CONFLICT (code, period) DO NOTHING""", data[period], page_size=500)
                conn.commit()
                print(f"💾 補月營收 {period}：原有 {have.get(period, 0)} 檔，來源 {len(data[period])} 檔", flush=True)
        conn.rollback()
    except Exception as exc:
        if conn is not None:
            conn.rollback()
        print(f"❌ 補月營收失敗: {type(exc).__name__}: {exc}", flush=True)
    finally:
        if conn is not None:
            release_db_connection(conn)
