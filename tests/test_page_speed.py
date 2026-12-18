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
