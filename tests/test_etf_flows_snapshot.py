"""今日訊號：資料沒更新就讀存好的內容，排程有新資料才重算。"""
import hashlib
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from main_function_loader import functions_tree

FILTERS = ("period", "start", "end", "sort", "all", "fund", "issuer")


def scope(stamps, build_seconds=0.0):
    store, builds = {}, []

    def build(data, day, args, read_snapshot=None):
        time.sleep(build_seconds)
        builds.append(dict(args))
        return f"<section>{len(builds)}</section>"

    def save(key, payload, data_date=None):
        store[key] = {"payload": payload}
        return True

    ns = dict(json=json, hashlib=hashlib, ETF_FLOWS_VIEW_PREFIX="flows:", _ETF_FLOWS_FILTERS=FILTERS,
              _ETF_FLOWS_LOCK=threading.Lock(), _etf_flows_stamp=lambda day: stamps["now"],
              _build_etf_flows_body=build, _save_shared_data_snapshot=save,
              _load_shared_data_snapshot=lambda key, max_age_seconds=None: store.get(key))
    exec(compile(functions_tree({"_etf_flows_body"}), "main.py", "exec"), ns)
    return ns["_etf_flows_body"], builds, store


DATA = {"products": {"00981A": {"kind": "台股"}}}


def test_reopening_reads_the_saved_view_until_the_schedule_writes_new_data():
    stamps = {"now": "17:00"}
    body, builds, _ = scope(stamps)
    assert body(DATA, "2026-12-23", {}) == body(DATA, "2026-12-23", {"fragment": "1"})
    assert len(builds) == 1
    stamps["now"] = "17:10"
    assert body(DATA, "2026-12-23", {}) == "<section>2</section>"


def test_two_simultaneous_opens_compute_once():
    body, builds, _ = scope({"now": "a"}, build_seconds=0.05)
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda _: body(DATA, "2026-12-23", {}), range(2))
    assert first == second and len(builds) == 1


def test_filters_have_their_own_saved_view_and_searches_are_not_saved():
    body, builds, store = scope({"now": "a"})
    body(DATA, "2026-12-23", {})
    body(DATA, "2026-12-23", {"sort": "net-out"})
    assert len(builds) == 2 and len(store) == 2
    body(DATA, "2026-12-23", {"q": "台積電"})
    body(DATA, "2026-12-23", {"q": "台積電"})
    assert len(builds) == 4 and len(store) == 2


def test_an_empty_catalog_is_not_saved():
    body, _, store = scope({"now": "a"})
    body({}, "2026-12-23", {})
    assert store == {}


@pytest.mark.skipif(not os.getenv("SHADOW_TEST_DSN"), reason="需要 SHADOW_TEST_DSN（本機測試資料庫）")
def test_stamp_follows_the_data_on_the_page_not_the_ten_minute_status():
    import psycopg2
    conn = psycopg2.connect(os.environ["SHADOW_TEST_DSN"])
    cur = conn.cursor()
    cur.execute("""CREATE TEMP TABLE shared_data_snapshots
                   (snapshot_key text primary key, computed_at timestamptz, payload jsonb)""")
    clock = iter(range(1000))

    def save(key, payload="{}"):
        cur.execute("""INSERT INTO shared_data_snapshots VALUES (%s, to_timestamp(%s), %s)
                       ON CONFLICT (snapshot_key) DO UPDATE SET computed_at = EXCLUDED.computed_at,
                       payload = EXCLUDED.payload""", (key, next(clock), payload))

    ns = dict(get_db_connection=lambda: conn, release_db_connection=lambda _: None,
              _etf_flows_version=lambda: "v", _shadow_read=lambda reader: "", _etf_flows_leader_day=None)
    exec(compile(functions_tree({"_etf_flows_stamp"}), "main.py", "exec"), ns)

    def changed():
        before, now = changed.last, ns["_etf_flows_stamp"]("2026-12-28")
        changed.last = now
        return before != now

    changed.last = None
    try:
        for key in ("active_etf_holdings:00981A", "active_etf_holdings_sync_status", "active_etf_dashboard_v1",
                    "active_etf_intelligence:v1:index", "industry-map:close:v1:twse:2026-12-28"):
            save(key)
        assert changed() and not changed()
        save("active_etf_holdings_sync_status", '{"updated_at": "17:10"}')
        save("active_etf_intelligence:v1:index")
        assert not changed()
        for key, payload in (("active_etf_holdings:00981A", "{}"), ("active_etf_holdings:00982A", "{}"),
                             ("active_etf_dashboard_v1", "{}"), ("industry-map:close:v1:tpex:2026-12-28", "{}"),
                             ("active_etf_intelligence:v1:index", '{"packed": "新"}')):
            save(key, payload)
            assert changed(), key
    finally:
        conn.rollback()
        conn.close()


def test_warming_skips_the_saved_page_and_rebuilds_only_on_new_data():
    stamps, asked = {"now": "a"}, []
    body, builds, store = scope(stamps)
    body.__globals__["_etf_flows_saved_stamp"] = lambda key: (
        asked.append(key), ((store.get(key) or {}).get("payload") or {}).get("stamp"))[1]
    body.__globals__["_load_shared_data_snapshot"] = None  # 預先算好時不准下載整頁
    body(DATA, "2026-12-23", {}, warm=True)
    body(DATA, "2026-12-23", {}, warm=True)
    assert len(builds) == 1 and len(asked) == 2
    stamps["now"] = "b"
    body(DATA, "2026-12-23", {}, warm=True)
    assert len(builds) == 2


class Holdings:
    """假的 shared_data_snapshots：版本相同就不送內容，並記下送了哪些 ETF。"""
    def __init__(self):
        self.rows, self.sent = {}, []

    def execute(self, sql, params):
        assert "xmin" in sql
        days, _legacy, keys, seen = params
        self.out = []
        for key, version in zip(keys, seen):
            if key in self.rows:
                now, history = self.rows[key]
                if now != version:
                    self.sent.append(key[-6:])
                self.out.append((key, now, None if now == version else json.dumps(
                    {day: rows for day, rows in history.items() if day in days})))

    def fetchall(self):
        return self.out


def test_only_changed_funds_are_downloaded_again():
    from etf_holdings_cache import HoldingsCache
    db, cache = Holdings(), HoldingsCache()
    one, two = {"2330": {"shares": 1}}, {"2330": {"shares": 2}}
    db.rows = {"active_etf_holdings:00981A": ("1", {"12-28": one}), "active_etf_holdings:00982A": ("1", {"12-24": one})}
    codes, days = ["00981A", "00982A", "00983A"], ["12-28", "12-25"]
    assert cache.read(db, codes, days) == {"00981A": {"12-28": one}}
    assert cache.read(db, codes, days) == {"00981A": {"12-28": one}} and db.sent == ["00981A", "00982A"]
    db.rows["active_etf_holdings:00982A"] = ("2", {"12-28": two})
    assert cache.read(db, codes, days) == {"00981A": {"12-28": one}, "00982A": {"12-28": two}}
    assert db.sent == ["00981A", "00982A", "00982A"]
    assert cache.read(db, codes, ["12-28"])["00981A"] == {"12-28": one} and len(db.sent) == 3
    # 多看幾天時，手上那份不夠，重抓。
    cache.read(db, codes, days + ["12-24"])
    assert len(db.sent) == 5
