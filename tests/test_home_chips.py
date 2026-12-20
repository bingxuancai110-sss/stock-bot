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
    page = hc.render_zones(date(2026, 12, 18), {"trust": [], "foreign": []}, "20261218", [], False, sheet=True)
    assert "hc-ztabs" in page and "下一週的資料進來" in page


def test_eps_yoy_compares_same_quarter_last_year():
    q = [(2025, 3, [0, 0, 0, 0, 10.0]), (2025, 4, [0, 0, 0, 0, 11]), (2026, 1, [0, 0, 0, 0, 12]),
         (2026, 2, [0, 0, 0, 0, 13]), (2026, 3, [0, 0, 0, 0, 15.0])]
    assert round(hc.eps_yoy(q)) == 50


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
    html = hc.render_zones(None, {"trust": [], "foreign": []}, None, [], False, sheet=True, margin=(d, items, 5))
    assert "融資減少" in html and 'id="hc-z3"' in html
