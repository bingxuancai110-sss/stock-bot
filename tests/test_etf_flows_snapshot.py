"""今日訊號：資料沒更新就讀存好的內容，排程有新資料才重算。"""
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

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
