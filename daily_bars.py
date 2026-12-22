"""單檔一年日線：各內頁共用同一份，行情來源暫時連不上就用上次存下來的。

同一檔會被 K 線、估值、籌碼好幾個請求同時要，各抓一次的話很快就被 Yahoo 限流。
這裡讓同時來的請求等同一次抓取，並把每檔每天的日線存一份到資料庫備用。
"""
from datetime import date
import threading
import time

LIMIT = 40  # 記憶體只留最近看過的幾檔
RETRY_AFTER = 20  # 剛失敗過就先別再問，直接用存下來的
_KEYS = ("opens", "highs", "lows", "closes", "volumes")


def pack(stock):
    """存檔用的精簡格式：「日期,開,高,低,收,量」一天一段。"""
    columns = [stock.get(key) or [] for key in ("close_dates", *_KEYS)]
    if not columns[0] or len({len(column) for column in columns}) != 1:
        return ""
    return ";".join(",".join([str(row[0])[:10], *("" if v is None else f"{v:g}" if abs(v) < 1e5 else str(round(v)) for v in row[1:])])
                    for row in zip(*columns))


def unpack(code, text):
    """還原成 get_realtime_stock 的欄位；內頁用得到的才有。"""
    rows = []
    for line in str(text or "").split(";"):
        parts = line.split(",")
        try:
            row = [date.fromisoformat(parts[0]), *(float(v) if v else None for v in parts[1:6])]
        except ValueError:
            continue
        if len(row) == 6 and row[4]:
            rows.append(row)
    if len(rows) < 2:
        return None
    days, *values = map(list, zip(*rows))
    stock = dict(zip(_KEYS, values), code=code, close_dates=days, close_date=days[-1].strftime("%Y%m%d"), source="上次保存的日線")
    close, before = stock["closes"][-1], stock["closes"][-2]
    stock.update(close=close, pct=(close / before - 1) * 100, high=stock["highs"][-1], low=stock["lows"][-1],
                 volume=stock["volumes"][-1] or 0, saved=True)
    return stock


class DailyBars:
    """fetch(code) 抓行情；load(code)／save(code, 文字, 日期) 讀寫備份；ttl() 是記憶體能留幾秒。"""

    def __init__(self, fetch, load, save, ttl):
        self._fetch, self._load, self._save, self._ttl = fetch, load, save, ttl
        self._lock = threading.Lock()
        self._memory, self._failed, self._running, self._stored = {}, {}, {}, {}

    def cached(self, code):
        """記憶體裡還新鮮的那份，沒有就 None；不連網。"""
        with self._lock:
            hit = self._memory.get(code)
        return hit[1] if hit and time.time() - hit[0] < self._ttl() else None

    def get(self, code):
        """日線；抓不到時回上次存的（帶 saved=True），都沒有才回 None。"""
        stock = self.cached(code)
        if stock:
            return stock
        with self._lock:
            waiting = self._running.get(code)
            if not waiting:
                mine = self._running[code] = [threading.Event(), None]
        if waiting:
            waiting[0].wait(25)
            return waiting[1]
        try:
            mine[1] = self._refresh(code)
        finally:
            with self._lock:
                self._running.pop(code, None)
            mine[0].set()
        return mine[1]

    def _refresh(self, code):
        stock, now = None, time.time()
        if now - self._failed.get(code, 0) >= RETRY_AFTER:
            try:
                stock = self._fetch(code)
            except Exception as exc:
                print(f"⚠️ 日線讀取失敗 {code}: {type(exc).__name__}", flush=True)
        if stock and stock.get("closes"):
            with self._lock:
                self._failed.pop(code, None)
                self._memory.pop(code, None)
                while len(self._memory) >= LIMIT:
                    self._memory.pop(next(iter(self._memory)))
                self._memory[code] = (time.time(), stock)
            self._keep(code, stock)
            return stock
        with self._lock:
            if len(self._failed) > 200:
                self._failed.clear()
            self._failed.setdefault(code, now)
            if now - self._failed[code] >= RETRY_AFTER:
                self._failed[code] = now
            hit = self._memory.get(code)
        if hit:
            return dict(hit[1], saved=True)
        try:
            return unpack(code, self._load(code))
        except Exception as exc:
            print(f"⚠️ 日線備份讀取失敗 {code}: {type(exc).__name__}", flush=True)
            return None

    def _keep(self, code, stock):
        """同一個交易日只存一次；寫資料庫不讓畫面等。"""
        day = str((stock.get("close_dates") or [""])[-1])[:10]
        if not day or self._stored.get(code) == day:
            return
        text = pack(stock)
        if not text:
            return
        if len(self._stored) > 500:
            self._stored.clear()
        self._stored[code] = day

        def work():
            try:
                self._save(code, text, day)
            except Exception as exc:
                self._stored.pop(code, None)
                print(f"⚠️ 日線備份失敗 {code}: {type(exc).__name__}", flush=True)
        threading.Thread(target=work, daemon=True).start()
