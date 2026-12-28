"""持股與自選股標籤：警示、觀察名單。"""
import caution
import json
import psycopg2
import snapshot_cache
import time
from db_core import get_db_connection, release_db_connection
from tw_calendar import taiwan_today



class _SwingStore:
    """波段清單的快照：每天一份收盤、每月一份營收，不過期。

    不進共享快照的記憶體快取：一次要讀 61 天，解開後留著會吃掉幾十 MB。
    只留壓縮後的一份，沒變就不重新下載。
    """
    def _run(self, work):
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            result = work(cur)
            conn.commit()
            cur.close()
            return result
        except Exception:
            conn.rollback()
            raise
        finally:
            release_db_connection(conn)

    def load(self, key):
        row = self._run(lambda cur: snapshot_cache.CACHE.read(cur, [key])).get(key)
        return row[2] if row else None

    def save(self, key, payload):
        self._run(lambda cur: cur.execute(
            """INSERT INTO shared_data_snapshots (snapshot_key, computed_at, payload, source_meta)
               VALUES (%s, NOW(), CAST(%s AS JSONB), CAST(%s AS JSONB))
               ON CONFLICT (snapshot_key) DO UPDATE SET
                   computed_at = EXCLUDED.computed_at, payload = EXCLUDED.payload""",
            (key, json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
             '{"source":"swing_list"}')))

    def delete(self, key):
        self._run(lambda cur: cur.execute("DELETE FROM shared_data_snapshots WHERE snapshot_key = %s", (key,)))


def load_strength_board():
    """最近一次排好的雷達名次；還沒排過或讀不到就回傳 None。"""
    import strength_list
    try:
        return _SwingStore().load(strength_list.BOARD_KEY)
    except Exception as exc:
        print(f"⚠️ 雷達名次讀取失敗：{type(exc).__name__}", flush=True)
        return None


_CAUTION_CACHE = {"at": 0.0, "rows": {}}


def _caution_flags():
    """{代號: 避雷結果}；讀不到或太舊就不標，不影響頁面。"""
    if time.time() - _CAUTION_CACHE["at"] < 600:
        return _CAUTION_CACHE["rows"]
    try:
        saved = _SwingStore().load(caution.FLAGS_KEY)
        _CAUTION_CACHE["rows"] = caution.fresh_rows(saved, taiwan_today())
    except Exception as exc:
        print(f"避雷標示讀取失敗：{type(exc).__name__}", flush=True)
    _CAUTION_CACHE["at"] = time.time()
    return _CAUTION_CACHE["rows"]


def _watch_run(work, tries=2):
    """自選股群組的一次交易。"""
    for attempt in range(tries):
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            result = work(cur)
            conn.commit()
            cur.close()
            return result
        except psycopg2.OperationalError:
            conn.rollback() if not conn.closed else None
            if attempt == tries - 1:
                raise
        except Exception:
            conn.rollback()
            raise
        finally:
            release_db_connection(conn)


def _tag_bought(uid, code, tag):
    """從自選股群組按「我買了」記的買進，標上每週換／每月換；標不上不影響記帳。"""
    import watch_groups
    try:
        _watch_run(lambda cur: watch_groups.bought(cur, str(uid), str(code), tag))
    except Exception as exc:
        print(f"⚠️ 買法標籤沒存到：{type(exc).__name__}", flush=True)


def _position_tags(uid):
    """({代號: 組別}, {每週換／每月換: 匯入過的代號}, {自己取名的組別: 名字})。中間那個用來問他漏標的持股，不會自己標。"""
    import watch_groups
    try:
        return _watch_run(lambda cur: watch_groups.holding_groups(cur, str(uid)))
    except Exception as exc:
        print(f"⚠️ 買法標籤讀不到：{type(exc).__name__}", flush=True)
        return {}, {}, {}
