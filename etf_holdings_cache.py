"""主動 ETF 每日持股的「沒變就不重傳」讀法，今日訊號重算時用。

傍晚各投信陸續公布，每次重算只有幾檔真的有新資料。版本（xmin，那一列每次改寫都會變）
和手上那份相同的 ETF 不再下載，而且只取需要的交易日，不取整包歷史。
"""
import json
import threading
import zlib

PREFIX = "active_etf_holdings:"
# 這兩檔早期存的持股沒有寫單位，當時一律是股數。
_WITHOUT_UNIT = [PREFIX + "00981A", PREFIX + "00403A"]

_SQL = """
    SELECT s.snapshot_key, s.xmin::text,
           CASE WHEN s.xmin::text = k.seen THEN NULL ELSE (
               SELECT COALESCE(jsonb_object_agg(item->>'day', item->'rows'), '{}'::jsonb)::text
               FROM jsonb_array_elements(s.payload->'history') AS history(item)
               WHERE item->>'day' = ANY(%s)
                 AND (item->>'unit' = 'shares' OR
                      (NOT (item ? 'unit') AND s.snapshot_key = ANY(%s)))
                 AND jsonb_typeof(item->'rows') = 'object'
                 AND item->'rows' <> '{}'::jsonb
                 AND NULLIF(item->>'source', '') IS NOT NULL
           ) END
    FROM unnest(%s::text[], %s::text[]) AS k(key, seen)
    JOIN shared_data_snapshots s ON s.snapshot_key = k.key
"""


class HoldingsCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.held = {}  # key -> (版本, 含哪些交易日, 壓縮後的 {日期: 持股})

    def read(self, cur, codes, days):
        """{ETF 代號: {日期: 持股}}；這些日期都沒有持股的 ETF 不列。"""
        wanted = frozenset(days)
        keys = [PREFIX + code for code in codes]
        with self.lock:
            held = {key: self.held[key] for key in keys
                    if key in self.held and wanted <= self.held[key][1]}
        cur.execute(_SQL, (sorted(wanted), _WITHOUT_UNIT, keys,
                           [held[key][0] if key in held else None for key in keys]))
        histories = {}
        for key, version, text in cur.fetchall():
            if text is None:
                text = zlib.decompress(held[key][2]).decode("utf-8")
            else:
                with self.lock:
                    self.held[key] = (version, wanted, zlib.compress(text.encode("utf-8"), 1))
            history = {day: rows for day, rows in json.loads(text).items() if day in wanted}
            if history:
                histories[key.removeprefix(PREFIX)] = history
        return histories


CACHE = HoldingsCache()
