"""每頁都會讀配色；不能每次另開新 DB 連線（Render→Supabase 一次 2～3 秒）。"""
import re
import threading
import time

from tests.main_function_loader import source


def _cached_store_class():
    src = source()
    block = re.search(r"(?ms)^class _CachedThemeStore:.*?(?=^def )", src)[0]
    ns = {"threading": threading, "time": time,
          "_WEB_UI_THEME_CACHE": {}, "_WEB_UI_THEME_CACHE_LOCK": threading.Lock(),
          "_WEB_UI_THEME_CACHE_SECONDS": 3600.0}
    exec(block, ns)
    return ns["_CachedThemeStore"]


class FakeStore:
    def __init__(self):
        self.reads, self.theme = 0, "mist"

    def read(self, uid):
        self.reads += 1
        return self.theme

    def save(self, uid, selected):
        self.theme = selected
        return selected


def test_theme_is_read_from_the_database_once_then_cached():
    inner = FakeStore()
    store = _cached_store_class()(inner)
    assert [store.read("u1") for _ in range(5)] == ["mist"] * 5
    assert inner.reads == 1


def test_saving_a_theme_updates_the_cache_immediately():
    inner = FakeStore()
    store = _cached_store_class()(inner)
    store.read("u1")
    assert store.save("u1", "paper") == "paper"
    assert store.read("u1") == "paper"
    assert inner.reads == 1


def test_theme_uses_the_shared_pool_not_a_new_connection():
    src = source()
    body = re.search(r"(?ms)^def _theme_preferences_store\(\):.*?(?=^def )", src)[0]
    assert "_CachedThemeStore(ThemeStore(get_db_connection, release_db_connection," in body
    assert "_taiex_reduction_connect" not in body


def test_page_open_activity_log_does_not_block_the_page():
    src = source()
    wrapper = re.search(r"(?ms)^def web_login_required\(view\):.*?(?=^def )", src)[0]
    assert 'record_activity_in_background(uid, feature, action="open", source="web")' in wrapper
    assert "record_activity(uid" not in wrapper
    assert "_ACTIVITY_EXECUTOR = ThreadPoolExecutor(max_workers=1" in src


def _parallel_pool_class(connect):
    import types
    import psycopg2.pool
    src = source()
    block = re.search(r"(?ms)^class _ParallelConnectPool\(.*?(?=^connection_pool = )", src)[0]
    ns = {"psycopg2": types.SimpleNamespace(pool=psycopg2.pool, connect=connect)}
    exec(block, ns)
    return ns["_ParallelConnectPool"]


class FakeConn:
    closed = 0

    def close(self):
        self.closed = 1


def test_new_db_connections_are_opened_in_parallel_not_one_by_one():
    def slow_connect(*a, **k):
        time.sleep(0.3)
        return FakeConn()

    pool = _parallel_pool_class(slow_connect)(0, 10)
    got = []
    started = time.monotonic()
    threads = [threading.Thread(target=lambda: got.append(pool.getconn())) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(got) == 6 and len({id(c) for c in got}) == 6
    assert time.monotonic() - started < 1.0  # 一條一條建要 1.8 秒


def test_pool_still_caps_connections_counting_ones_being_opened():
    import psycopg2.pool
    pool = _parallel_pool_class(lambda *a, **k: FakeConn())(0, 2)
    a, b = pool.getconn(), pool.getconn()
    try:
        pool.getconn()
        raise AssertionError("expected exhausted")
    except psycopg2.pool.PoolError:
        pass
    pool.putconn(a)  # minconn=0：歸還即關閉，名額空出來
    assert a.closed and isinstance(pool.getconn(), FakeConn)


def test_failed_connect_frees_its_slot():
    import psycopg2.pool
    calls = []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("boom")
        return FakeConn()

    pool = _parallel_pool_class(flaky)(0, 1)
    try:
        pool.getconn()
    except OSError:
        pass
    assert isinstance(pool.getconn(), FakeConn)


def test_production_pool_uses_parallel_connect():
    assert "connection_pool = _ParallelConnectPool(" in source()
