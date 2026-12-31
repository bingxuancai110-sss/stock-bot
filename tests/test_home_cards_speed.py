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

    ns = load({"_build_market_pulse_html", "_market_pulse_waits_for_close", "_market_pulse_placeholder"},
              taiwan_now=lambda: datetime(2026, 12, 23, 9, 5), is_twse_trading_day=lambda day: True,
              fetch_taiex_summary=no_download, _HotRankDayStore=no_download, _restore_market_pulse=no_download)
    assert ns["_build_market_pulse_html"]() == ""
    assert ns["_market_pulse_placeholder"]() == ""


def test_market_pulse_is_only_hidden_while_the_market_is_open():
    def hidden(hour, minute, open_day=True):
        return load({"_market_pulse_waits_for_close"}, taiwan_now=lambda: datetime(2026, 12, 23, hour, minute),
                    is_twse_trading_day=lambda day: open_day)["_market_pulse_waits_for_close"]()
    assert hidden(9, 0) and hidden(13, 29)
    assert not hidden(8, 59) and not hidden(13, 30) and not hidden(10, 0, open_day=False)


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


TW = timezone(timedelta(hours=8))
OLD = {"levels": {"2330": [90, 110]}, "notes": [
    {"code": "2330", "name": "台積電", "text": "跌破月線，外資連賣 4 天", "tone": "down", "limit": "down",
     "parts": [["跌破月線", "down"], ["外資連賣 4 天", "down"]]},
    {"code": "2317", "name": "鴻海", "text": "離支撐 1.0%", "tone": "warn", "limit": "", "parts": [["離支撐 1.0%", "warn"]]}]}


def watch(age, closed=lambda at, ready=None: False, saved=True, wait=False, same_day=True):
    calls = []
    key = (("2330",), datetime.now(TW).date() if same_day else date(2030, 1, 1))
    ns = load({"web_home_watch", "_home_watch_payload", "_home_watch_view"}, time=time, datetime=datetime, TW_TZ=TW,
              get_positions=lambda uid: [{"code": "2330"}], merge_positions=lambda rows: rows,
              taiwan_today=lambda: datetime.now(TW).date() if same_day else date(2030, 1, 1), jsonify=lambda data: data,
              _HOME_WATCH_CACHE={key: (time.time() - age, OLD)} if saved else {},
              saved_after_last_close=closed, _HOME_WATCH_SETTLED=(20, 0),
              _HOME_WATCH_FRESH_SECONDS=300, _HOME_WATCH_STALE_SECONDS=1800, _HOME_WATCH_KEEP_SECONDS=4 * 86400,
              _saved_home_watch=lambda uid, k: None,
              _refresh_home_watch=lambda *a: calls.append("background"),
              _build_home_watch=lambda *a: calls.append("now") or "new")
    if wait:
        return ns["_home_watch_payload"]("u", [{"code": "2330"}]), calls
    return ns["web_home_watch"]("u")[0], calls


def test_home_watch_serves_recent_result_and_recomputes_behind():
    assert watch(10) == (OLD, [])
    view, calls = watch(600)
    assert calls == ["background"] and view["pending"] and view["as_of"] and view["notes"] == OLD["notes"]


def test_home_watch_never_makes_the_page_wait_and_drops_outdated_price_notes():
    view, calls = watch(4000)
    assert calls == ["background"] and view["pending"] and view["levels"] == OLD["levels"]
    assert [(n["code"], n["text"], n["limit"]) for n in view["notes"]] == [("2330", "外資連賣 4 天", "")]
    assert OLD["notes"][0]["limit"] == "down"      # 原本那份沒被改到
    view, calls = watch(4000, same_day=False)
    assert view["notes"] == [] and "/" in view["as_of"] and calls == ["background"]
    for view, calls in (watch(5 * 86400, same_day=False), watch(0, saved=False)):
        assert view == {"ok": True, "notes": [], "levels": {}, "pending": True} and calls == ["background"]


def test_line_card_still_waits_for_the_new_numbers():
    assert watch(600, wait=True) == (OLD, ["background"])
    assert watch(4000, wait=True) == ("new", ["now"])


def test_home_watch_made_after_the_close_is_used_until_the_next_open():
    assert watch(40000, lambda at, ready=None: True) == (OLD, [])
    assert watch(40000, lambda at, ready=None: ready is None) == (OLD, ["background"])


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
