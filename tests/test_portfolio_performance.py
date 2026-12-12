from datetime import date, datetime, timedelta
import html
from pathlib import Path
import json
from urllib.parse import urlencode
import math

import pytest

from main_function_loader import functions_tree
from portfolio_performance import parse_twse_stock_month, repair_valuations


def d(day):
    return date(2026, 9, day)


def snap(day, value, cost=200):
    return {"date": d(day), "value": value, "cost": cost, "taiex": 100}


@pytest.fixture
def twr():
    scope = {"math": math}
    exec(compile(functions_tree({"compute_twr"}), "main.py", "exec"), scope)
    return scope["compute_twr"]


def test_split_correction_removes_both_spikes_without_inventing_a_close(twr):
    snaps = [snap(1, 1000), snap(2, 340), snap(3, 350), snap(4, 1060), snap(7, 1080)]
    events = [("6669", d(2), d(4), 100, 300, 200, 200)]
    fixed, corrected, unresolved = repair_valuations(
        snaps, events, {}, lambda code, days: {d(2): 3.4, d(3): 3.5})
    assert (corrected, unresolved) == (2, 0)
    assert [row["date"] for row in fixed] == [d(1), d(2), d(3), d(7)]
    assert [value for _, value in twr(fixed, realized={})] == pytest.approx([0, 2, 5, 8])
    assert snaps[1]["value"] == 340


def test_missing_price_or_same_stock_trade_keeps_unknown_interval_out_of_return(twr):
    snaps = [snap(1, 1000), snap(2, 340), snap(3, 350), snap(4, 1060), snap(7, 1080), snap(8, 1100)]
    events = [("6669", d(2), d(4), 100, 300, 200, 200)]
    for trades, close in [({"6669": {d(3)}}, lambda *_: {d(2): 3.4}), ({}, lambda *_: {})]:
        fixed, corrected, unresolved = repair_valuations(snaps, events, trades, close)
        assert (corrected, unresolved) == (0, 2)
        result = twr(fixed, realized={})
        assert [day for day, _ in result] == [d(7), d(8)]
        assert result[-1][1] == pytest.approx(100 * (1100 / 1080 - 1))


def test_unmatched_sale_restarts_allowing_new_returns_to_accumulate(twr):
    snaps = [snap(1, 1000, 1000), snap(2, 800, 750), snap(3, 840, 750), snap(4, 880, 750)]
    assert twr(snaps, realized=None) == []
    result = twr(snaps, realized={d(2): (250, None)})
    assert [day for day, _ in result] == [d(2), d(3), d(4)]
    assert [value for _, value in result] == pytest.approx([0, 5, 10])


def test_valid_cash_flows_and_large_verified_gain_are_preserved(twr):
    snaps = [snap(1, 1000, 1000), snap(2, 1700, 1500), snap(3, 1400, 1100)]
    result = twr(snaps, realized={d(3): (400, 470)})
    assert result[-1][1] == pytest.approx(32)
    assert twr([snap(1, 1000), snap(7, 2000)], realized={})[-1][1] == pytest.approx(100)


def test_twse_month_parser_requires_matching_fund_and_month():
    payload = {"stat": "OK", "title": "115年09月 6669 緯穎 各日成交資訊",
               "fields": ["日期", "收盤價"],
               "data": [["115/09/02", "2,390"], ["115/10/01", "2,300"], ["115/09/03", "--"]]}
    assert parse_twse_stock_month(payload, "6669", d(1)) == {"2026-09-02": 2390}
    assert parse_twse_stock_month(payload, "2330", d(1)) == {}


def test_resumed_personal_curve_renders_with_the_verified_start(twr):
    scope = {"math": math, "datetime": datetime, "timedelta": timedelta,
             "html": html, "json": json, "urlencode": urlencode}
    source = Path("main.py").read_text(encoding="utf8")
    start = source.index("def render_trend_chart(")
    end = source.index("\ndef _clear_portfolio_trend_html_cache(", start)
    exec(compile(source[start:end], "main.py", "exec"), scope)
    snaps = [snap(1, 1000, 1000), snap(2, 800, 750), snap(3, 840, 750), snap(4, 880, 750)]
    curve = twr(snaps, realized={d(2): (250, None)})
    markup = scope["render_trend_chart"](snaps, return_curve=curve)
    assert 'id="portfolio-trend"' in markup
    assert "績效從 2026-09-02 起重新累積" in markup
    assert "暫時無法確認組合報酬" not in markup
