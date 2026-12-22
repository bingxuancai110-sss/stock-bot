"""黑馬內頁價值卡：估值、營收、獲利的計算與白話判讀。"""
import datetime as dt
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import wb_value  # noqa: E402

LAST = dt.date(2026, 12, 21)


def _closes(prices):
    return [(LAST - dt.timedelta(days=len(prices) - 1 - i), p) for i, p in enumerate(prices)]


def _quarters(eps, start=(113, 4), gross=30.0):
    out, (y, s) = [], start
    for e in eps:
        out.append((y, s, [1000.0, gross * 10, 200.0, 100.0, e]))
        y, s = (y, s + 1) if s < 4 else (y + 1, 1)
    return out


def _market(pe, pb=2.0, dy=3.0, peer_pe=20.0, peers=6):
    table = {"1111": {"pe": pe, "pb": pb, "yield": dy}}
    table.update({f"20{i:02d}": {"pe": peer_pe, "pb": 2.0, "yield": 3.0} for i in range(peers)})
    table["9999"] = {"pe": 500.0, "pb": 50.0, "yield": 0.1}  # 別的產業，不能算進來
    return table, {**{c: "27" for c in table}, "9999": "24"}


REV = [("11509", 110000.0, 10.0, 8.0), ("11510", 120000.0, 20.0, 9.0), ("11511", 130000.0, 30.0, 10.0)]


def _build(prices, market, rev=REV, quarters=None, valued_on=LAST):
    return wb_value.build("1111", _closes(prices), market[0], valued_on, market[1], "通信網路業", rev, quarters or [])


def test_valuation_moves_with_the_latest_close():
    # 官方本益比是前一天 100 元算的；今天 110 元，本益比要跟著變，殖利率則變低
    data = _build([100.0, 110.0], _market(10.0, pb=2.0, dy=3.3), valued_on=LAST - dt.timedelta(days=1))["value"]
    assert data["pe"] == pytest.approx(11) and data["pb"] == pytest.approx(2.2) and data["yield"] == pytest.approx(3.0)
    assert data["eps"] == pytest.approx(10)
    assert data["peer"]["pe"] == 20 and data["peers"] == 6 and data["state"] == "cheap"
    assert data["peg"] == pytest.approx(1.1)


def test_too_few_peers_is_not_a_comparison():
    data = _build([100.0], _market(10.0, peers=3))
    assert data["value"]["peer"]["pe"] is None and data["value"]["state"] is None
    assert "同業中位數" not in "".join(wb_value.render(data))


def test_own_history_uses_only_reports_already_published():
    quarters = _quarters([1, 1, 1, 1, 1, 1, 1, 3.0])  # 最後一季（115Q3）11/14 才公告
    prices = [60.0] * 250
    data = _build(prices, _market(10.0, peer_pe=10.0), quarters=quarters)["value"]
    assert data["band"]["high"] == pytest.approx(15) and data["band"]["now"] == pytest.approx(10)
    assert data["band"]["cheaper"] == 0 and data["eps"] == 6
    # 官方本益比和季報算出來差太多（例如股數變動）就不畫，免得兩個數字打架
    assert _build(prices, _market(14.0), quarters=quarters)["value"]["band"] is None


def test_revenue_streak_and_last_year():
    revenue = wb_value._revenue(REV)
    assert [round(m["last"], 2) for m in revenue["months"]] == [1.0, 1.0, 1.0]
    assert revenue["streak"] == 3 and revenue["state"] == "up" and revenue["recent"] == 20
    assert "近 3 個月，每個月都比去年同月多" in wb_value._revenue_card(revenue)
    falling = wb_value._revenue([("11509", 1e5, 12.0, 1.0), ("11510", 1e5, -20.0, 0.0), ("11511", 1e5, -30.0, -3.0)])
    assert falling["state"] == "down" and falling["streak"] == 2
    assert "已經連續 2 個月比去年同月少" in wb_value._revenue_card(falling)


@pytest.mark.parametrize("eps,state,words", [
    ([1, 1, 1, 1, 2, 2, 2, 2], "up", "營收和獲利都在成長"),
    ([2, 2, 2, 2, 1, 1, 1, 1], "down", "營收有成長，獲利還沒跟上"),
    ([1, 1, 1, 1, 1, 1, 1, 1], "flat", "營收有成長，獲利還沒跟上"),
    ([-1, -1, -1, -1, 1, 1, 1, 1], "turn", "已經轉虧為盈"),
    ([1, 1, 1, 1, -1, -1, -1, -1], "loss", "營收有成長，但還在虧損"),
])
def test_profit_state_and_verdict(eps, state, words):
    data = _build([100.0], _market(None if state == "loss" else 20.0), quarters=_quarters(eps))
    assert data["profit"]["state"] == state and words in data["verdict"]
    top, cards = wb_value.render(data)
    assert ("算不出來" in cards) == (state == "loss") and "None" not in top + cards and "nan" not in top + cards


def test_missing_quarter_is_not_summed_as_a_year():
    quarters = _quarters([1, 1, 1, 1, 2, 2, 2, 2])
    del quarters[5]
    assert wb_value._profit(quarters)["eps4"] is None


def test_financial_stock_has_no_margins_and_nothing_at_all_is_none():
    quarters = [(y, s, [None, None, None, None, v[4]]) for y, s, v in _quarters([1.0] * 8)]
    assert "毛利率" not in wb_value._profit_card(wb_value._profit(quarters))
    assert _build([100.0], ({}, {}), rev=[]) is None


def test_valuation_snapshot_is_dated_by_the_official_file():
    from main_function_loader import functions_tree
    env = {"re": re, "date": dt.date}
    exec(compile(functions_tree(["_valuation_source_day"]), "main.py", "exec"), env)
    day = env["_valuation_source_day"]
    assert day([{"Date": "1151221"}], [{"Date": "1151218"}]) == dt.date(2026, 12, 18)
    assert day([], None) is None and day([{"Code": "1101"}]) is None


def test_blackhorse_keeps_only_basic_indicators():
    js = (ROOT / "static/workbench-kline.js").read_text(encoding="utf-8")
    assert "blackhorse: ['法人', 'MACD', 'KD']" in js
    assert "ALL = ['MACD', 'KD', 'RSI', '法人', '乖離', 'OBV', 'DMI', 'ATR']" in js and "radar: ALL" in js
