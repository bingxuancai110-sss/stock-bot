"""首頁三張卡片：盤中不白抓、重啟後先給上次的內容。"""
import threading
import time
from datetime import date, datetime, timedelta, timezone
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
                _home_chips_saved_key=lambda: "k", _home_chips_stale=lambda at: at != 123.0,
                _load_shared_data_snapshot=lambda key, age: saved)


def test_saved_chips_are_used_after_a_restart_and_still_count_as_stale():
    ns = load({"_restore_home_chips"}, **chips_scope({"payload": {"html": "<b>old</b>"}}))
    ns["_restore_home_chips"]()
    assert ns["_HOME_CHIPS_CACHE"] == {"at": 0.0, "html": "<b>old</b>"}


def test_chips_saved_after_the_evening_data_are_not_rebuilt():
    ns = load({"_restore_home_chips"}, **chips_scope({"payload": {"html": "<b>night</b>", "at": 123.0}}))
    ns["_restore_home_chips"]()
    assert ns["_HOME_CHIPS_CACHE"] == {"at": 123.0, "html": "<b>night</b>"}


def test_missing_saved_chips_leaves_the_cache_empty():
    ns = load({"_restore_home_chips"}, **chips_scope(None))
    ns["_restore_home_chips"]()
    assert ns["_HOME_CHIPS_CACHE"]["html"] is None


def watch(age, closed=lambda at, ready=None: False):
    calls = []
    key = (("2330",), date(2026, 12, 23))
    ns = load({"web_home_watch", "_home_watch_payload"}, time=time,
              get_positions=lambda uid: [{"code": "2330"}], merge_positions=lambda rows: rows,
              taiwan_today=lambda: key[1], jsonify=lambda data: data,
              _HOME_WATCH_CACHE={key: (time.time() - age, "old")},
              saved_after_last_close=closed, _HOME_WATCH_SETTLED=(20, 0),
              _HOME_WATCH_FRESH_SECONDS=300, _HOME_WATCH_STALE_SECONDS=1800,
              _saved_home_watch=lambda uid, k: None,
              _refresh_home_watch=lambda *a: calls.append("background"),
              _build_home_watch=lambda *a: calls.append("now") or "new")
    return ns["web_home_watch"]("u")[0], calls


def test_home_watch_serves_recent_result_and_recomputes_behind():
    assert watch(10) == ("old", [])
    assert watch(600) == ("old", ["background"])
    assert watch(4000) == ("new", ["now"])


def test_home_watch_made_after_the_close_is_used_until_the_next_open():
    assert watch(40000, lambda at, ready=None: True) == ("old", [])
    assert watch(40000, lambda at, ready=None: ready is None) == ("old", ["background"])


TW = timezone(timedelta(hours=8))


def after_close(saved, now, ready=(13, 45)):
    ns = load({"saved_after_last_close", "last_closed_session"}, datetime=datetime, timedelta=timedelta, TW_TZ=TW,
              is_twse_trading_day=lambda day: day.weekday() < 5 and day != date(2026, 12, 25))
    return ns["saved_after_last_close"](datetime(*saved, tzinfo=TW).timestamp(), ready, datetime(*now, tzinfo=TW))


def test_result_saved_after_the_close_lasts_until_the_next_open():
    night = (2026, 12, 23, 22, 0)
    assert after_close(night, (2026, 12, 24, 7, 37), (20, 0))
    assert after_close(night, (2026, 12, 24, 8, 59), (20, 0))
    assert not after_close(night, (2026, 12, 24, 9, 0), (20, 0))
    assert not after_close(night, (2026, 12, 24, 14, 0))
    assert not after_close((2026, 12, 23, 12, 0), (2026, 12, 24, 7, 37))   # 盤中算的不能當收盤
    assert not after_close((2026, 12, 23, 15, 0), (2026, 12, 24, 7, 37), (20, 0))
    assert not after_close((2026, 12, 24, 14, 0), (2026, 12, 24, 15, 0), (20, 0))


def test_result_lasts_through_a_holiday_and_the_weekend():
    assert after_close((2026, 12, 24, 14, 0), (2026, 12, 25, 10, 0))
    assert after_close((2026, 12, 24, 21, 0), (2026, 12, 28, 8, 0), (20, 0))
    assert not after_close((2026, 12, 24, 21, 0), (2026, 12, 28, 9, 30), (20, 0))


def test_history_fetched_in_the_evening_is_not_refetched_next_morning():
    def stale(closed, age, series="a", period="b"):
        ns = load({"_homepage_history_stale"}, time=time, saved_after_last_close=lambda at, ready: closed,
                  _HOMEPAGE_QUOTE_SETTLED=(18, 0), _HOMEPAGE_QUOTE_MAP_REFRESH_AFTER=1800)
        return ns["_homepage_history_stale"](1000, series, period, now=1000 + age)
    assert not stale(True, 40000)
    assert stale(False, 10) and stale(False, 1800, "a", "a") and not stale(False, 10, "a", "a")


def pulse(saved, closed):
    ns = load({"_restore_market_pulse"}, _MARKET_PULSE_CACHE={"at": 0.0, "html": None},
              _MARKET_PULSE_LOCK=threading.Lock(), _market_pulse_saved_key=lambda: "k",
              _load_shared_data_snapshot=lambda key, age: saved, saved_after_last_close=lambda at: closed)
    ns["_restore_market_pulse"]()
    return ns["_MARKET_PULSE_CACHE"]


def test_market_pulse_comes_back_after_a_restart_only_until_the_next_open():
    saved = {"payload": {"html": "<b>card</b>", "at": 5.0}}
    assert pulse(saved, True) == {"at": 5.0, "html": "<b>card</b>"}
    assert pulse(saved, False)["html"] is None
    assert pulse(None, True)["html"] is None


def marks(cached, old):
    calls = []
    ns = load({"web_stock_marks"}, request=SimpleNamespace(args={"codes": "2330,2317"}),
              _STOCK_CODE=__import__("re").compile(r"\d{4}"), _cached_stock_marks=lambda codes: dict(cached),
              _old_stock_marks=lambda codes: {c: v for c, v in old.items() if c in codes},
              _refresh_stock_marks=lambda codes: calls.append(("behind", codes)),
              _compute_stock_marks=lambda codes: calls.append(("now", codes)) or {c: {"v": 1} for c in codes},
              _latest_close_day=lambda: (None, {}), jsonify=lambda **data: data)
    return ns["web_stock_marks"]("u")[0], calls


def test_old_marks_are_returned_at_once_and_flagged_for_a_second_fetch():
    body, calls = marks({}, {"2330": {"v": 0}})
    assert body["stale"] == ["2330"]
    assert calls == [("behind", ["2330"]), ("now", ["2317"])]


def test_fresh_marks_need_no_work():
    body, calls = marks({"2330": {"v": 1}, "2317": {"v": 1}}, {})
    assert body["stale"] == [] and calls == []
