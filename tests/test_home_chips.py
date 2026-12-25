from datetime import date

import home_chips as hc


def test_lock_board_counts_consecutive_buying_from_latest_day():
    d1, d2, d3, d4 = date(2026, 12, 15), date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18)
    rows = [("2330", d, "台積電", 0, 200) for d in (d2, d3, d4)] + [("2330", d1, "台積電", 0, -5)]
    rows += [("1111", d, "甲", 500, 0) for d in (d3, d4)]           # 只連 2 天
    rows += [("0050", d, "ETF", 900, 900) for d in (d1, d2, d3, d4)]  # ETF 不算
    day, board = hc.lock_board(rows, {"2330": 1_000_000, "1111": 1_000_000})
    assert day == d4
    assert [r["code"] for r in board["trust"]] == ["2330"]
    assert board["trust"][0]["streak"] == 3 and board["trust"][0]["lots"] == 600
    assert round(board["trust"][0]["pct"], 1) == 60.0
    assert board["foreign"] == []


def test_big_board_ranks_weekly_increase_and_skips_fully_held():
    latest = {"2330": [80.5, 1200, 900000], "2317": [60.0, 900, 500000], "9999": [99.0, 3, 600],
              "1234": [40.0, 10, 100]}
    prev = {"2330": [80.0, 1190, 900000], "2317": [61.0, 905, 500000], "9999": [97.0, 3, 600],
            "1234": [30.0, 5, 100]}
    out = hc.big_board(latest, prev, {"2330": "台積電"})
    assert [r["code"] for r in out] == ["2330"]
    assert round(out[0]["diff"], 2) == 0.5 and out[0]["holder_diff"] == 10


def test_render_zones_sheet_and_empty_tdcc_message():
    page = hc.render_zones(date(2026, 12, 18), {"trust": [], "foreign": []}, "20261218", [], False)
    assert "hc-ztabs" in page and "下一週的資料進來" in page


def test_margin_board_ranks_by_relative_drop():
    import home_chips as hc
    import datetime as dt
    day = lambda n: dt.date(2026, 12, 19 - n)
    days = [(day(i), {"2330": [10000, -200, 0, 0], "2317": [2000, -500, 0, 0], "9999": [100, -90, 0, 0],
                      "0050": [9000, -900, 0, 0]}) for i in range(5)]
    d, items = hc.margin_board(days, {"2317": "鴻海"})
    assert d == day(0)
    assert [r["code"] for r in items] == ["2317", "2330"]  # 比例大的在前；小餘額與非個股排除
    assert items[0]["drop"] == 2500 and items[0]["name"] == "鴻海"
    assert hc.margin_board(days[:2])[1] == []
    html = hc.render_zones(None, {"trust": [], "foreign": []}, None, [], False, margin=(d, items, 5))
    assert "融資減少" in html and 'id="hc-z3"' in html


def test_lock_board_all_kind_amount_and_sort_modes():
    d = [date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18)]
    rows = [("2330", x, "台積電", 300, 200, 100) for x in d]       # 三大法人每天 600
    rows += [("2317", x, "鴻海", 100, 0, 0) for x in d]
    day, board = hc.lock_board(rows, {"2330": 25_000_000, "2317": 1_000_000}, prices={"2330": 1000, "2317": 200})
    assert [r["code"] for r in board["all"]] == ["2317", "2330"]       # 佔股本：鴻海較高
    assert board["all"][1]["lots"] == 1800 and round(board["all"][1]["amt"], 2) == 18.0
    assert [r["code"] for r in hc._lock_sorted(board["all"], "l")] == ["2330", "2317"]
    assert [r["code"] for r in hc._lock_sorted(board["all"], "a")] == ["2330", "2317"]
    page = hc.render_lock(day, board)
    assert "hc-l-aa" in page and "三大法人" in page and "金額" in page


def test_render_lock_limits_to_ten_rows():
    d = [date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18)]
    rows = [(str(1100 + i), x, f"股{i}", 400, 0) for i in range(15) for x in d]
    _, board = hc.lock_board(rows, {str(1100 + i): 1_000_000 for i in range(15)})
    assert len(hc._lock_sorted(board["foreign"], "p")) == 10


def test_bubble_inlines_prepared_body_and_carries_its_day():
    day = date(2026, 12, 26)
    assert "data-hc-inline" not in hc.placeholder(day)
    page = hc.placeholder(day, "<p>已備好</p>")
    assert "已備好" in page and "data-hc-loaded" in page and 'data-hc-fab="2026-12-26"' in page


def test_bubble_shows_only_on_closed_days():
    import threading
    import time

    from tests.main_function_loader import functions_tree
    scope = {"time": time, "_HOME_CHIPS_LOCK": threading.Lock(), "_restore_home_chips": lambda: None,
             "_HOME_CHIPS_CACHE": {"html": "<p>x</p>", "at": time.time()}, "_home_chips_stale": lambda at: False}
    exec(compile(functions_tree({"_home_chips_placeholder"}), "<home>", "exec"), scope)
    for day, closed in ((date(2026, 12, 24), False), (date(2026, 12, 25), True), (date(2026, 12, 26), True)):
        scope.update(taiwan_today=lambda day=day: day, is_twse_trading_day=lambda d, closed=closed: not closed)
        assert ("hc-bubble" in scope["_home_chips_placeholder"]()) is closed


def test_scoped_css_leaves_the_bubble_behind():
    css = hc.scoped_css("#wb-rows")
    assert "#hv2" not in css and "#wb-rows .hc-card" in css and "hc-bubble" not in css and "hc-fold" not in css
