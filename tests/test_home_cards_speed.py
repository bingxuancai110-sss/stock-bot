"""首頁三張卡片：盤中不白抓、重啟後先給上次的內容。"""
import threading
import time
from datetime import date, datetime
from types import SimpleNamespace

from main_function_loader import functions_tree


def load(names, **scope):
    exec(compile(functions_tree(names), "main.py", "exec"), scope)
    return scope


def test_market_pulse_skips_public_downloads_before_the_close():
    def no_download(*args, **kwargs):
        raise AssertionError("盤中不該抓公開資料")

    ns = load({"_build_market_pulse_html"},
              taiwan_now=lambda: datetime(2026, 12, 23, 10, 0),
              fetch_taiex_summary=lambda: {"date": "today"},
              _market_date_matches=lambda value, day: True,
              _HotRankDayStore=no_download)
    assert ns["_build_market_pulse_html"]() == ""


def chips_scope(saved):
    return dict(_HOME_CHIPS_CACHE={"at": 0.0, "html": None}, _HOME_CHIPS_LOCK=threading.Lock(),
                _home_chips_saved_key=lambda: "k",
                _load_shared_data_snapshot=lambda key, age: saved)


def test_saved_chips_are_used_after_a_restart_and_still_count_as_stale():
    ns = load({"_restore_home_chips"}, **chips_scope({"payload": {"html": "<b>old</b>"}}))
    ns["_restore_home_chips"]()
    assert ns["_HOME_CHIPS_CACHE"] == {"at": 0.0, "html": "<b>old</b>"}


def test_missing_saved_chips_leaves_the_cache_empty():
    ns = load({"_restore_home_chips"}, **chips_scope(None))
    ns["_restore_home_chips"]()
    assert ns["_HOME_CHIPS_CACHE"]["html"] is None


def watch(age):
    calls = []
    key = (("2330",), date(2026, 12, 23))
    ns = load({"web_home_watch"}, time=time,
              get_positions=lambda uid: [{"code": "2330"}], merge_positions=lambda rows: rows,
              taiwan_today=lambda: key[1], jsonify=lambda data: data,
              _HOME_WATCH_CACHE={key: (time.time() - age, "old")},
              _HOME_WATCH_FRESH_SECONDS=300, _HOME_WATCH_STALE_SECONDS=1800,
              _saved_home_watch=lambda uid, k: None,
              _refresh_home_watch=lambda *a: calls.append("background"),
              _build_home_watch=lambda *a: calls.append("now") or "new")
    return ns["web_home_watch"]("u")[0], calls


def test_home_watch_serves_recent_result_and_recomputes_behind():
    assert watch(10) == ("old", [])
    assert watch(600) == ("old", ["background"])
    assert watch(4000) == ("new", ["now"])
