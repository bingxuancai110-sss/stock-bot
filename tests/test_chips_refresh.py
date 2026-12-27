"""籌碼頁資料日落後時要自己補算（12/23 停在 12/21 的回歸測試）。"""
from datetime import date, datetime
from main_function_loader import functions_tree, source as main_source

SOURCE = main_source()


def _load(latest):
    scope, started = {"date": date, "datetime": datetime, "_latest_inst_history_date": lambda: latest}, []
    scope["_start_chips_background_refresh"] = lambda: started.append(1)
    exec(compile(functions_tree(("_leaderboard_date", "_refresh_chips_if_behind")), "main.py", "exec"), scope)
    return scope["_refresh_chips_if_behind"], started


def test_refreshes_only_when_missing_or_behind():
    check, started = _load(date(2026, 12, 23))
    assert check({"payload": {"available": True}, "data_date": "2026-12-21"})
    assert check({"payload": {"available": True}, "data_date": None})
    assert check({"payload": {"available": False, "building": True}})
    assert len(started) == 3
    assert not check({"payload": {"available": True}, "data_date": "2026-12-23"})
    assert not check({"payload": {"available": False}})
    assert not check(None)
    assert len(started) == 3


def test_saved_date_comes_from_the_history_table():
    body = SOURCE[SOURCE.index("def build_chips_payload("):SOURCE.index("def _refresh_chips_if_behind(")]
    assert '_latest_inst_history_date() or _t86_cache.get("data_date")' in body
