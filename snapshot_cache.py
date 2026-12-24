"""共享快照的「沒變就不重傳」讀法。

每次仍然問資料庫一次，所以看到的一定是最新版；但版本（xmin，那一列每次改寫都會變）
和手上那份相同時，資料庫只回版本，不再把整包內容送一次。
手上那份以壓縮後的文字保存，全部快照約 29 MB 壓完不到 10 MB。
"""
from collections import OrderedDict
import json
import os
import threading
import zlib

_SQL = """
    SELECT s.snapshot_key, s.data_date, s.computed_at, s.source_meta, s.xmin::text,
           CASE WHEN s.xmin::text = k.seen THEN NULL ELSE s.payload::text END
    FROM unnest(%s::text[], %s::text[]) AS k(key, seen)
    JOIN shared_data_snapshots s ON s.snapshot_key = k.key
"""
_KEEP_FROM = 2048                 # 比這還小的內容不值得留


class SnapshotCache:
    def __init__(self, max_bytes):
        self.max_bytes = max_bytes
        self.lock = threading.Lock()
        self.held = OrderedDict()  # key -> (版本, 壓縮後內容)
        self.size = 0

    def read(self, cur, keys):
        """{key: (data_date, computed_at, payload, source_meta)}；不存在的 key 不列。"""
        keys = list(dict.fromkeys(keys))
        with self.lock:
            held = {key: self.held[key] for key in keys if key in self.held}
        cur.execute(_SQL, (keys, [held[key][0] if key in held else None for key in keys]))
        out = {}
        for key, data_date, computed_at, source_meta, version, text in cur.fetchall():
            if text is None:
                text = zlib.decompress(held[key][1]).decode("utf-8")
                self._touch(key)
            else:
                self._keep(key, version, text)
            out[key] = (data_date, computed_at, json.loads(text), source_meta)
        return out

    def _touch(self, key):
        with self.lock:
            if key in self.held:
                self.held.move_to_end(key)

    def _keep(self, key, version, text):
        packed = zlib.compress(text.encode("utf-8"), 1) if len(text) >= _KEEP_FROM else None
        with self.lock:
            old = self.held.pop(key, None)
            if old:
                self.size -= len(old[1])
            if packed is None or len(packed) > self.max_bytes // 4:
                return
            self.held[key] = (version, packed)
            self.size += len(packed)
            while self.size > self.max_bytes:
                _key, (_version, dropped) = self.held.popitem(last=False)
                self.size -= len(dropped)


CACHE = SnapshotCache(int(float(os.environ.get("SNAPSHOT_CACHE_MB", "12")) * 1024 * 1024))
