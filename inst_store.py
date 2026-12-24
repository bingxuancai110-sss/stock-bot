"""三大法人買賣超（inst_history）全市場資料：整個程序共用一份，資料沒更新就不重讀。

首頁籌碼、早報、法人轉向、產業地圖、策略研究都要「全市場近幾週」或「最新一天」，
以前各讀各的，每次兩三萬列。寫入都經過 save_t86_history，寫完呼叫 changed() 就會重讀。
內容壓縮存放（近 25 天約 3 萬列，不到 1 MB），用到才解開。
"""
import pickle
import threading
import time
import zlib
from datetime import timedelta

WINDOW_DAYS = 25
PROBE_SECONDS = 300               # 多久確認一次最新日期與檔數
MAX_AGE_SECONDS = 6 * 3600        # 有人直接改資料庫時，最晚多久會看到

_COLUMNS = "code, trade_date, name, foreign_net_lots, trust_net_lots, dealer_net_lots, total_net_lots"


class InstStore:
    def __init__(self, query, today, clock=time.monotonic):
        """query(sql, params) 回傳所有列；today() 回傳台灣日期。"""
        self.query, self.today, self.clock = query, today, clock
        self.lock = threading.RLock()
        self.version = 0
        self.probe = None          # (讀取時間, version, (最新日, 檔數))
        self.held = {}             # 名稱 -> (讀取時間, 標記, 壓縮內容)

    def changed(self):
        with self.lock:
            self.version += 1

    def _stamp(self):
        """資料有沒有變的標記；日期、檔數或 changed() 任何一個動了就不同。"""
        now = self.clock()
        if not self.probe or self.probe[1] != self.version or now - self.probe[0] >= PROBE_SECONDS:
            version = self.version
            row = self.query("""SELECT trade_date, COUNT(*) FROM inst_history
                                WHERE trade_date = (SELECT MAX(trade_date) FROM inst_history)
                                GROUP BY trade_date""", ())
            self.probe = (now, version, tuple(row[0]) if row else (None, 0))
        return self.probe[1:]

    def _rows(self, name, extra, sql, params):
        stamp, now = (self._stamp(), extra), self.clock()
        saved = self.held.get(name)
        if saved and saved[1] == stamp and now - saved[0] < MAX_AGE_SECONDS:
            return pickle.loads(zlib.decompress(saved[2]))
        rows = self.query(sql, params)
        self.held[name] = (now, stamp, zlib.compress(pickle.dumps(rows, pickle.HIGHEST_PROTOCOL), 1))
        return rows

    def latest_day(self):
        with self.lock:
            return self._stamp()[1][0]

    def window(self, days=WINDOW_DAYS):
        """普通股近 days 個日曆天（最多 WINDOW_DAYS）：(code, 日期, name, 外資, 投信, 自營, 合計)。"""
        today = self.today()
        since = today - timedelta(days=min(days, WINDOW_DAYS))
        with self.lock:
            rows = self._rows("window", today, f"""SELECT {_COLUMNS} FROM inst_history
                WHERE trade_date >= %s AND code ~ '^[1-9][0-9]{{3}}$'""", (today - timedelta(days=WINDOW_DAYS),))
        return [row for row in rows if row[1] >= since]

    def day(self, day):
        """某交易日全部代號（含 ETF），依代號排序；欄位同 window。"""
        with self.lock:
            return self._rows("day", str(day), f"SELECT {_COLUMNS} FROM inst_history WHERE trade_date = %s ORDER BY code", (day,))
