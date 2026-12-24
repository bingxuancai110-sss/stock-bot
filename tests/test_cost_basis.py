"""大家的成本：換手模型、當沖、還原股利、現價分界與畫面文字。"""
import datetime as dt
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import chip_data  # noqa: E402
import cost_basis  # noqa: E402
import home_watch
import price_levels


def _stock(rows, adj=None):
    """rows: [(低, 高, 收, 量)]，前面補 20 天沒有成交的日子湊滿最少天數。"""
    rows = [(rows[0][2],) * 3 + (0,)] * 20 + list(rows)
    days = [dt.date(2026, 1, 1) + dt.timedelta(days=i) for i in range(len(rows))]
    return {"close_dates": days, "lows": [r[0] for r in rows], "highs": [r[1] for r in rows], "closes": [r[2] for r in rows],
            "volumes": [r[3] for r in rows], "adj_closes": ([adj[0]] * 20 + list(adj)) if adj else [r[2] for r in rows]}


def test_new_buyers_replace_old_holders_in_proportion():
    # 100 元換手一半，再於 50 元換手一半：100 元的人剩四分之一、50 元一半、更早的四分之一
    data = cost_basis.compute(_stock([(100, 100, 100, 500), (50, 50, 50, 500), (60, 60, 60, 0)]), 1000)
    assert data["trapped"] == pytest.approx(.25)
    assert data["profit"] == pytest.approx(.5)
    assert data["unknown"] == pytest.approx(.25)
    assert data["average"] == pytest.approx((100 * .25 + 50 * .5) / .75)
    assert data["trapped"] + data["profit"] + data["unknown"] == pytest.approx(1)


def test_day_trades_do_not_change_holders():
    rows = [(100, 100, 100, 1000), (50, 50, 50, 1000), (60, 60, 60, 0)]
    assert cost_basis.compute(_stock(rows), 1000)["unknown"] == 0
    half = cost_basis.compute(_stock(rows), 1000, [("2026-01-01", .5)])
    assert half["unknown"] == pytest.approx(.25)
    assert half["trapped"] == pytest.approx(.25)


def test_dividends_lower_the_cost_and_filled_days_keep_the_factor():
    # 100 元買進後配息 10%：成本 90，現價 95 是賺的；中間補值那天沒有還原價也要一起扣
    stock = _stock([(100, 100, 100, 100), (100, 100, 100, 100), (100, 100, 100, 100), (95, 95, 95, 0)], adj=[90, 100, 90, 95])
    data = cost_basis.compute(stock, 1000)
    assert data["trapped"] == 0
    assert data["average"] == pytest.approx(90)


def test_a_day_straddling_the_price_is_split_not_dropped():
    data = cost_basis.compute(_stock([(90, 110, 105, 1000)]), 1000)
    assert data["trapped"] == pytest.approx(.25)
    assert data["profit"] == pytest.approx(.75)


def test_zone_finds_where_most_holders_bought():
    parts = [(100, 110, .3), (150, 151, .05)]
    start, end, share = cost_basis._zone(parts, 90, 160)
    assert 97 < start < 102 and 108 < end < 113
    assert share == pytest.approx(.3, abs=.04)
    assert cost_basis._zone(parts, 200, 300) is None
    assert cost_basis._zone(parts, 100, 100) is None


def test_weekly_bars_keep_the_extremes_and_last_close():
    bars = [("2026-12-21", 10, 12, 9, 11), ("2026-12-22", 11, 15, 10, 14), ("2026-12-28", 14, 16, 13, 15)]
    assert cost_basis._weekly(bars) == [["2026-12-21", 10, 15, 9, 14], ["2026-12-28", 14, 16, 13, 15]]


def test_periods_only_show_when_there_is_enough_history():
    rows = [(100 + i % 7, 104 + i % 7, 102 + i % 7, 10) for i in range(120)]
    short = cost_basis.render("1111", "測試", cost_basis.compute(_stock(rows[:30]), 1000))
    full = cost_basis.render("1111", "測試", cost_basis.compute(_stock(rows), 1000))
    assert [f'class="cb-t-{key}"' in short for key in ("3m", "6m", "1y")] == [True, False, False]
    assert [f'class="cb-t-{key}"' in full for key in ("3m", "6m", "1y")] == [True, True, True]
    assert full.count(" checked") == 1


def _range(*tail, adj=None):
    """在 90–110 之間來回，高點 110、低點 90，再接最後幾天的 (最高, 收盤)。"""
    wave = [100, 104, 108, 104, 100, 96, 92, 96] * 9
    rows = [(c - 2, c + 2, c, 5) for c in wave] + [(c - 1, h, c, 5) for h, c in tail]
    return cost_basis.compute(_stock(rows, adj and [adj] * len(wave) + [c for _h, c in tail]), 1000)


def test_prices_are_near_and_match_the_stock_page():
    data = _range((101, 100))
    block, bars = data["pressure"], [(day, close, high, low) for day, _o, high, low, close in data["bars"]]
    assert (block["stop"], block["high"]) == price_levels.pair(bars[:-1], 100)
    today = home_watch.levels(bars)      # 今日頁的持股卡片
    assert (today["support"], today["resistance"]) == (block["stop"], block["high"])
    assert 88 < block["stop"] < 100 < block["high"] < 112 and block["state"] == "ahead"


def test_far_away_crowd_is_not_the_pressure():
    """台達電的例子：一大群人套在現價上方六成，壓力仍然要看現價附近。"""
    rows = [(198, 202, 200, 25)] * 30 + [(c - 2, c + 2, c, 1) for c in [100, 104, 108, 104, 100, 96, 92, 96] * 9]
    data = cost_basis.compute(_stock(rows), 1000)
    assert data["pressure"]["high"] < 115
    assert "上方最多人套牢在" in cost_basis.render("1111", "測試", data)


def test_state_follows_the_close():
    assert _range((111, 101))["pressure"]["state"] == "inside"
    broke = _range((101, 100), (113, 112))["pressure"]
    assert broke["state"] == "broke" and broke["line"] < 112
    failed = _range((101, 100), (90, 86))["pressure"]
    assert failed["state"] == "failed" and failed["line"] > 86
    # 跌破後又站回來，或過了三天，都不再當成新訊號
    assert _range((101, 100), (90, 86), (101, 100))["pressure"]["state"] != "failed"
    assert _range((101, 100), (90, 86), *[(87, 86)] * 4)["pressure"]["state"] == "ahead"


def test_ex_dividend_drop_is_not_a_break():
    assert _range((101, 100), (88, 87))["pressure"]["state"] == "failed"
    rows = [(c - 2, c + 2, c, 5) for c in [100, 104, 108, 104, 100, 96, 92, 96] * 9] + [(99, 101, 100, 5), (86, 88, 87, 5)]
    stock = _stock(rows)
    stock["adj_closes"] = [c * .87 for c in stock["closes"][:-1]] + [87]
    assert cost_basis.compute(stock, 1000)["pressure"]["state"] != "failed"


def test_new_high_has_no_pressure_and_short_history_says_so():
    rows = [(99 + i, 101 + i, 100 + i, 10) for i in range(90)]
    rows[-1] = (190, 200, 200, 10)
    data = cost_basis.compute(_stock(rows), 1000)
    assert data["pressure"]["high"] is None and data["pressure"]["stop"] < 200
    assert "找不到" in cost_basis.render("1111", "測試", data)
    short = cost_basis.compute(_stock([(99, 101, 100, 10)] * 2), 1000)
    assert short["pressure"] is None and "日線太短" in cost_basis.render("1111", "測試", short)


def test_far_prices_still_match_the_stock_page_and_say_they_are_far():
    """台光電的例子：個股頁寫壓力 4,227.5，這裡不能說沒有壓力。"""
    rows = [(c - 2, c + 2, c, 5) for c in [100, 104, 108, 104, 100, 96, 92, 96] * 9] + [(79, 81, 80, 5), (75, 77, 76, 5), (71, 73, 72, 5)]
    data = cost_basis.compute(_stock(rows), 1000)
    assert data["pressure"]["high"] > 72 * 1.2 and price_levels.text(data["pressure"]["high"]) in cost_basis.render("1111", "測試", data)
    rows = [(c - 2, c + 2, c, 5) for c in [100, 104, 108, 104, 100, 96, 92, 96] * 9] + [(159, 161, 160, 5)]
    data = cost_basis.compute(_stock(rows), 1000)
    html = cost_basis.render("1111", "測試", data)
    assert data["pressure"]["high"] is None and data["pressure"]["stop"] < 128
    assert data["pressure"]["trail"] == 128 and "收盤跌破 128 就賣" in html and "太遠，不適合當停損" in html and "縮小到 13%" not in html


def test_fast_climb_uses_the_day_before_the_gaps():
    """全景軟體的例子：連續跳空大漲，支撐是跳空前那根的低點，不是兩個月前的低點。"""
    old = [(day, c, c + 2, c - 2) for day, c in enumerate([80, 84, 88, 84, 80, 76, 74, 76] * 7)]
    climb = [(100, 95, 96, 88), (101, 104, 104, 100), (102, 114, 114, 107), (103, 125, 127, 108), (104, 138, 138, 118), (105, 131, 148, 127),
             (106, 137, 144, 135), (107, 151, 151, 136), (108, 166, 166, 162), (109, 182, 182, 182), (110, 200, 200, 186), (111, 220, 220, 196)]
    bars = old + climb
    support, _pressure = price_levels.pair(bars, 222)
    assert support == 136 and price_levels.structure_level(bars, 222, "support")[0] == 136
    assert price_levels.trail([bar[1] for bar in bars] + [222], support) == (177.6, 222)
    # 沒有跳空的急漲，看最近一段整理區的低點；減資造成的跳空不算起漲
    flat = old + [(200 + i, 100 + i % 3, 103, 97) for i in range(8)] + [(210 + i, 108 + i * 8, 112 + i * 8, 98 + i * 8) for i in range(6)]
    assert price_levels.pair(flat, 150)[0] == 97
    split = old + [(200 + i, 160 + i % 3, 163, 157) for i in range(3)]
    assert price_levels._launch(split, 170) != 74
    # 已經比最高收盤低兩成，不再給移動停損價
    assert price_levels.trail([200, 150], 100) == (None, 200) and price_levels.trail([100, 100], 95) == (None, None)


def test_advice_names_the_two_prices():
    for tail, title in (([(101, 100)], "碰到壓力"), ([(101, 100), (90, 86)], "停損價到了"), ([(101, 100), (113, 112)], "可以續抱")):
        data = _range(*tail)
        html, block = cost_basis.render("1111", "測試", data), data["pressure"]
        for text in (title, "收盤站上，續抱" if block["high"] else "沒有", "不保證" if block["stop"] else "沒有", *(price_levels.text(block[k]) for k in ("high", "stop") if block[k])):
            assert text in html


def test_ratio_uses_the_quarter_of_that_day():
    ratios = [("2026-01-01", .1), ("2026-04-01", .3)]
    assert [cost_basis._ratio_at(ratios, d) for d in ("2020-05-05", "2026-02-01", "2026-04-01", "2027-01-01")] == [.1, .1, .3, .3]


def test_not_enough_data_is_reported_instead_of_guessed():
    assert cost_basis.compute(None, 1000) is None
    assert cost_basis.compute(_stock([(1, 1, 1, 1)]), None) is None
    assert cost_basis.compute(_stock([(100, 100, 100, 0)]), 1000) is None
    assert "還算不出" in cost_basis.render("1111", "測試", None)


def test_page_says_the_three_shares_and_that_it_is_an_estimate():
    html = cost_basis.render("1111", "<測試>", cost_basis.compute(
        _stock([(100, 100, 100, 500), (50, 50, 50, 500), (60, 60, 60, 0)]), 1000))
    for text in ("<b>66.7</b>", "套牢 25%", "賺錢 50%", "查不到 25%", "2026 年 1 月以前就持有", "估算", "&lt;測試&gt;"):
        assert text in html
    assert "<測試>" not in html
    # 賺錢紅、套牢綠，和持股頁同一個意思
    assert '<span class="cb-up">賺錢' in html and '<span class="cb-down">套牢' in html


def test_bundled_ratios_cover_listed_otc_and_etf():
    for code in ("2330", "8069", "0050"):
        ratios = cost_basis.day_trade_ratios(code)
        assert len(ratios) >= 4 and all(0 <= v < 1 for _d, v in ratios)
        assert [d for d, _v in ratios] == sorted(d for d, _v in ratios)
    assert cost_basis.day_trade_ratios("nope") == []


def test_outstanding_shares_come_from_the_tdcc_total_row():
    text = "資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%\n20261218,2330  ,15,1467,21804756662,84.08\n20261218,2330  ,17,3397562,25932364970,100.00\n"
    assert chip_data.parse_outstanding(text) == ("20261218", {"2330": 25932364970})
