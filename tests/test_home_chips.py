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
