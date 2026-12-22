"""證交所晚間更正法人資料：只重寫有變的列，抓不到就不當作完成。"""
import datetime as dt
import threading
import time

from main_function_loader import functions_tree

NAMES = {"_t86_revision_slot", "_t86_changed_rows", "_revise_t86_history", "_run_t86_revision"}


def _row(total, name="X"):
    return {"name": name, "foreign_net_lots": total, "trust_net_lots": 0,
            "dealer_net_lots": 0, "total_net_lots": total}


def _scope(official, stored, tpex=({}, None), snapshot=None):
    saved, marks, refreshed = [], [], []
    ns = {
        "time": type("T", (), {"sleep": staticmethod(lambda _s: None), "time": staticmethod(time.time)}),
        "threading": threading,
        "_t86_stored_days": lambda limit: dict(list(stored.items())[:limit]),
        "_fetch_t86_for_date": lambda day: dict(official[day]) if day in official else None,
        "fetch_tpex_for_day": lambda day: tpex[0] if tpex[1] == day else None,
        "save_t86_history": lambda day, data: saved.append((day, sorted(data))),
        "_load_shared_data_snapshot": lambda key, max_age_seconds=None: snapshot,
        "_save_shared_data_snapshot": lambda key, payload, **kw: marks.append(payload),
        "_start_chips_background_refresh": lambda: refreshed.append("chips"),
        "_start_turning_background_refresh": lambda: refreshed.append("turning"),
        "_t86_cache": {"cache_date": "today"},
        "_T86_REVISION_KEY": "k",
    }
    exec(compile(functions_tree(NAMES), "main.py", "exec"), ns)
    return ns, saved, marks, refreshed


def test_only_changed_rows_are_rewritten():
    ns, saved, marks, refreshed = _scope(
        {"20261221": {"6285": _row(14972), "2330": _row(8944)}},
        {"20261221": {"6285": (12274, 0, 0, 12274), "2330": (8944, 0, 0, 8944)}})
    assert ns["_run_t86_revision"]("s1") is True
    assert saved == [("20261221", ["6285"])]
    assert refreshed == ["chips", "turning"] and ns["_t86_cache"]["cache_date"] is None
    assert marks == [{"slot": "s1", "backfilled": True, "changed": 1}]


def test_otc_rows_only_join_the_matching_day():
    stored = {"20261221": {"6488": (1, 0, 0, 1)}, "20261218": {"6488": (1, 0, 0, 1)}}
    ns, saved, _marks, _r = _scope({"20261221": {}, "20261218": {"2330": _row(5)}}, stored,
                                   tpex=({"6488": _row(7)}, "20261221"))
    ns["_fetch_t86_for_date"] = lambda day: {"2330": _row(5)}
    ns["_revise_t86_history"](2)
    assert saved == [("20261221", ["2330", "6488"]), ("20261218", ["2330"])]


def test_failed_fetch_is_retried_later_and_unchanged_day_writes_nothing():
    ns, saved, marks, refreshed = _scope({}, {"20261221": {"2330": (1, 0, 0, 1)}})
    assert ns["_run_t86_revision"]("s1") is False and marks == [] and saved == []
    ns, saved, marks, refreshed = _scope({"20261221": {"2330": _row(1)}}, {"20261221": {"2330": (1, 0, 0, 1)}})
    assert ns["_run_t86_revision"]("s1") is True and saved == [] and refreshed == []


def test_done_slot_and_ten_day_backfill_once():
    days = {"202612%02d" % d: {} for d in range(21, 9, -1)}
    seen = []
    ns, *_ = _scope({d: {"2330": _row(1)} for d in days}, days,
                    snapshot={"payload": {"slot": "s1", "backfilled": True}})
    ns["_fetch_t86_for_date"] = lambda day: seen.append(day) or {"2330": _row(1)}
    assert ns["_run_t86_revision"]("s1") is True and seen == []
    ns["_run_t86_revision"]("s2")
    assert len(seen) == 2
    ns["_load_shared_data_snapshot"] = lambda key, max_age_seconds=None: None
    seen.clear()
    ns["_run_t86_revision"]("s3")
    assert len(seen) == 10


def test_slots():
    ns, *_ = _scope({}, {})
    slot = ns["_t86_revision_slot"]
    assert slot(dt.datetime(2026, 12, 21, 20, 5)) == "2026-12-21:pm"
    assert slot(dt.datetime(2026, 12, 22, 7, 59)) == "2026-12-22:am"
    assert slot(dt.datetime(2026, 12, 21, 19, 59)) is None
    assert slot(dt.datetime(2026, 12, 21, 8, 0)) is None  # 週一早上沒有前一晚要補
    assert slot(dt.datetime(2026, 12, 26, 21, 0)) is None  # 週六晚上
