from datetime import date

import exright_auto as ea


def test_remember_keeps_only_stock_dividends_and_first_seen():
    sched = [
        {"code": "6669", "name": "緯穎", "ex_date": "2026-12-22", "stock": 1.98422578, "cash": 0},
        {"code": "2330", "name": "台積電", "ex_date": "2026-12-22", "stock": 0, "cash": 5},
        {"code": "6596", "name": "寬宏", "ex_date": "2026-12-10", "stock": 0, "cash": 0},
    ]
    store, changed = ea.remember({}, sched, "2026-12-19T20:00")
    assert changed and list(store["events"]) == ["6669|2026-12-22"]
    store2, changed2 = ea.remember(store, sched, "2026-12-20T08:00")
    assert not changed2 and store2["events"]["6669|2026-12-22"]["first_seen"] == "2026-12-19T20:00"


def test_due_requires_announcement_before_ex_date_and_recent_window():
    store = {"events": {
        "a|2026-12-22": {"code": "a", "ex_date": "2026-12-22", "stock": 1, "first_seen": "2026-12-19T20:00"},
        "b|2026-12-10": {"code": "b", "ex_date": "2026-12-10", "stock": 1, "first_seen": "2026-12-19T20:00"},
        "c|2026-12-01": {"code": "c", "ex_date": "2026-12-01", "stock": 1, "first_seen": "2026-11-20T08:00"},
        "d|2026-12-30": {"code": "d", "ex_date": "2026-12-30", "stock": 1, "first_seen": "2026-12-19T20:00"},
    }}
    assert [e["code"] for e in ea.due(store, date(2026, 12, 19))] == []
    assert [e["code"] for e in ea.due(store, date(2026, 12, 22))] == ["a"]
    # 上線後才看到、但除權日早已過的（b）不補做；超過 7 天的（c）也不做。
    assert [e["code"] for e in ea.due(store, date(2026, 12, 23))] == ["a"]


def test_plan_lots_6669_like_ratio_keeps_total_cost_and_skips_lots_after_ex_date():
    lots = [(1, 60, 3000.0, date(2026, 5, 1)), (2, 40, 3300.0, None), (3, 10, 1100.0, date(2026, 12, 22))]
    plan, before, after = ea.plan_lots(lots, "2026-12-22", 2.98422578)
    assert (before, after) == (100, 298)
    assert sum(p[3] for p in plan) == 298
    assert all(p[0] != 3 for p in plan)
    total_before = 60 * 3000 + 40 * 3300
    total_after = sum(p[3] * p[4] for p in plan)
    assert abs(total_before - total_after) < 1


def test_plan_lots_rejects_bad_ratio_and_empty():
    assert ea.plan_lots([(1, 100, 10.0, None)], "2026-12-22", 1.0)[0] == []
    assert ea.plan_lots([(1, 100, 10.0, None)], "2026-12-22", 50)[0] == []
    assert ea.plan_lots([], "2026-12-22", 2)[0] == []
