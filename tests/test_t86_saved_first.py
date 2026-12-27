"""開頁先給存好的法人資料，不在使用者的請求裡等證交所。"""
import threading
import time
from datetime import datetime, timedelta

from tests.main_function_loader import functions_tree

NAMES = {"_t86_refresh_due", "_t86_day_missed", "_saved_institutional_data", "fetch_institutional_data", "_fetch_institutional_data_impl", "_issued_shares"}
SAVED = {str(1000 + i): {"name": "x"} for i in range(1200)}


def load(now, saved=(SAVED, "20261222"), t86=None):
    calls, threads = [], []
    scope = {"time": time, "timedelta": timedelta, "taiwan_now": lambda: now, "_T86_REFRESH_LOCK": threading.Lock(),
             "_ISSUED_SHARES_LOCK": threading.Lock(),
             "_t86_cache": {}, "_load_latest_institutional_history": lambda: saved,
             "_fetch_t86_for_date": lambda day: calls.append(day) or (t86 or {}).get(day),
             "save_t86_history": lambda *a: None, "fetch_tpex_for_day": lambda day: {}, "fetch_tpex_institutional": lambda: ({}, None),
             "_refresh_in_thread": threads.append}
    exec(compile(functions_tree(NAMES), "<t86>", "exec"), scope)
    return scope, calls, threads


def test_page_gets_saved_data_and_refreshes_in_background():
    scope, calls, threads = load(datetime(2026, 12, 24, 7, 39))
    assert scope["fetch_institutional_data"](wait=False) == SAVED
    assert calls == [] and len(threads) == 1
    threads[0]()                                   # 背景這次才連證交所，試過就不再每頁都試
    assert calls and calls[0] == "20261224"
    scope["fetch_institutional_data"](wait=False)
    assert len(threads) == 1


def test_official_timeouts_never_fall_back_to_an_older_day():
    scope, calls, _ = load(datetime(2026, 12, 24, 7, 39), t86={"20261221": {"2330": {"name": "舊的"}}})
    assert scope["fetch_institutional_data"]() == SAVED
    assert scope["_t86_cache"]["data_date"] == "20261222" and calls == ["20261224", "20261223"]


def test_new_day_replaces_saved_one():
    scope, _, _ = load(datetime(2026, 12, 24, 16, 0), t86={"20261224": {"2330": {"name": "新的"}}})
    assert scope["fetch_institutional_data"]() == {"2330": {"name": "新的"}}
    assert scope["fetch_institutional_data"](wait=False) == {"2330": {"name": "新的"}}


def test_first_ever_run_still_fetches():
    scope, calls, _ = load(datetime(2026, 12, 24, 16, 0), saved=({}, None), t86={"20261224": {"2330": {"name": "新的"}}})
    assert scope["fetch_institutional_data"](wait=False) == {"2330": {"name": "新的"}} and calls


def test_issued_shares_use_saved_copy_first(monkeypatch):
    import market_pulse
    monkeypatch.setattr(market_pulse, "_cache", {})
    monkeypatch.setattr(market_pulse, "fetch_issued_shares", lambda http: {"2330": 2})
    scope, _, threads = load(datetime(2026, 12, 24, 7, 39))
    saves = []
    scope.update(requests=None, taiwan_today=lambda: None, _save_shared_data_snapshot=lambda *a, **k: saves.append(a[0]),
                 _load_shared_data_snapshot=lambda *a: {"payload": {"2330": 1}})
    assert scope["_issued_shares"]() == {"2330": 1} and len(threads) == 1
    threads[0]()
    assert scope["_issued_shares"]() == {"2330": 2} and saves == ["issued_shares"]
