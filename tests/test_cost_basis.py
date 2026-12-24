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
    assert sum(b["ratio"] for b in data["bins"]) + data["unknown"] == pytest.approx(1)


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
    assert sum(b["ratio"] for b in data["bins"] if b["above"]) == pytest.approx(.25)
    assert any(b["high"] == pytest.approx(105) for b in data["bins"])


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
    for text in ("平均成本約 <b>66.7</b>", "<b>25%</b> 套牢", "<b>50%</b> 獲利", "2026 年 1 月以前就持有", "現價 60.00", "估算", "&lt;測試&gt;"):
        assert text in html
    assert html.count('class="chip-now"') == 1


def test_bundled_ratios_cover_listed_otc_and_etf():
    for code in ("2330", "8069", "0050"):
        ratios = cost_basis.day_trade_ratios(code)
        assert len(ratios) >= 4 and all(0 <= v < 1 for _d, v in ratios)
        assert [d for d, _v in ratios] == sorted(d for d, _v in ratios)
    assert cost_basis.day_trade_ratios("nope") == []


def test_outstanding_shares_come_from_the_tdcc_total_row():
    text = "資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%\n20261218,2330  ,15,1467,21804756662,84.08\n20261218,2330  ,17,3397562,25932364970,100.00\n"
    assert chip_data.parse_outstanding(text) == ("20261218", {"2330": 25932364970})
