"""大家的成本：換手模型、當沖、還原股利、現價分界與畫面文字。"""
import datetime as dt
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import chip_data  # noqa: E402
import cost_basis  # noqa: E402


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


def _pressure(*closes):
    """200 元附近換手一半，跌到 100 盤整，再接最後幾天的收盤。"""
    rows = [(198, 202, 200, 25)] * 30 + [(99, 101, 100, 1)] * 60 + [(c, c, c, 1) for c in closes]
    return cost_basis.compute(_stock(rows), 1000)["pressure"]


def test_pressure_follows_the_price_through_the_zone():
    ahead = _pressure(100)
    assert ahead["state"] == "ahead"
    assert 190 < ahead["low"] < 200 < ahead["high"] < 210 and ahead["stop"] < ahead["low"]
    assert ahead["share"] == pytest.approx(.5, abs=.06)
    assert _pressure(150, 200)["state"] == "inside"
    assert _pressure(150, 200, 215)["state"] == "broke"
    assert _pressure(150, 200, 170)["state"] == "failed"
    # 跌回超過五個交易日就不再當成新訊號
    assert _pressure(150, 200, *[150] * 8)["state"] == "ahead"


def test_no_pressure_when_nobody_is_above():
    rows = [(99 + i, 101 + i, 100 + i, 10) for i in range(90)]
    data = cost_basis.compute(_stock(rows), 1000)
    assert data["pressure"] is None
    assert "上方沒有大批套牢的人" in cost_basis.render("1111", "測試", data)


def test_advice_names_the_two_prices():
    data = cost_basis.compute(_stock([(198, 202, 200, 25)] * 30 + [(99, 101, 100, 1)] * 60 + [(150, 150, 150, 1), (200, 200, 200, 1), (170, 170, 170, 1)]), 1000)
    html = cost_basis.render("1111", "測試", data)
    for text in ("沒過套牢區，賣出訊號", "收盤站上", "收盤跌破", "不保證", cost_basis._money(data["pressure"]["stop"])):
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
