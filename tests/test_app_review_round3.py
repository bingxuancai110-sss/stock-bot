"""第三輪檢視：看得到的內容（要注意、個股概況 ETF、估值、大盤指數）。"""
import re
from datetime import date

import home_watch
import market_pulse
import stock_page
import wb_value

ROW = {"category": "高股息", "rank": 3, "return_pct": 16.7, "market_return_pct": 32.2, "excess_pct": -15.5,
       "max_drawdown_pct": -24.8, "distribution_annualized_yield_pct": 9.4, "asset_size_billion": 5684.0,
       "holders": 1672000, "end_date": "2026-12-23",
       "distribution_recent_records": [{"amount": 0.7, "ex_date": "2026-09-16", "payment_date": "2026-10-13"},
                                       {"amount": 1.25, "ex_date": "2026-12-16", "payment_date": "2027-01-13"}],
       "score_breakdown": {"同期超額報酬": 7.0, "絕對價格報酬": 5, "配息殖利率": 37, "回撤控制": 3, "波動控制": 2, "資料完整度": 10}}


def test_limit_down_comes_first_even_without_other_reason():
    def stock(code, limit="", **level):
        return {"code": code, "name": code, "weight": 1, "levels": level, "streak": 0, "limit": limit}
    out = home_watch.notes([stock("A", close=99, support=80, broke_ma20=True), stock("B", "up"), stock("C", "down"), stock("D")])
    assert [(item["code"], item["tone"], item["text"]) for item in out] == [("C", "down", ""), ("B", "up", ""), ("A", "warn", "跌破月線")]


def test_etf_row_shows_return_against_market_and_latest_payout():
    page = stock_page.render_answers("00919", None, None, None, [], etf={"long": ROW, "short": {}})
    row = page[page.index('data-q="etf"'):page.index('data-q="events"')]
    text = re.sub(r"<[^>]+>", " ", row)
    for word in ("輸大盤", "+16.7%", "+32.2%", "5,684 億", "167.2 萬", "第 3 名", "1.25 元", "12/16", "1/13"):
        assert word in text
    assert 'data-q="etf"' not in stock_page.render_answers("00919", None, None, None, [], etf={})


def test_etf_score_uses_plain_names():
    assert stock_page.etf_factors(ROW) == [{"name": "贏大盤", "value": 7.0}, {"name": "漲幅", "value": 5.0},
                                           {"name": "配息", "value": 37.0}, {"name": "抗跌", "value": 5.0}]
    assert "抗跌 5" in stock_page.score_line(64, stock_page.etf_factors(ROW))
    assert stock_page.etf_factors({}) == []


def test_valuation_moves_with_latest_price():
    closes = [(date(2026, 12, 21), 100.0), (date(2026, 12, 23), 90.0)]
    raw = {"pe": 20, "pb": 2, "yield": 4.5}
    pe, pb, dy = wb_value.to_latest(raw, closes, date(2026, 12, 21))
    assert (round(pe, 6), round(pb, 6), round(dy, 6)) == (18, 1.8, 5)
    assert wb_value.to_latest(raw, closes, None) == (20, 2, 4.5)
    assert wb_value.to_latest({}, closes, date(2026, 12, 21)) == (None, None, None)


def test_pulse_shows_index_level():
    taiex = {"close": "37,271.13", "sign": "-", "pts": "1,396.36", "pct": "-3.61", "date": "20261223"}
    board = {"day": "2026-12-23", "up": 4, "down": 6, "count": 10}
    page = market_pulse.render(market_pulse.build_pulse(board, None, None, [], "", taiex=taiex))
    assert "37,271.13" in page and "▼1,396.36（-3.61%）" in page and "12/23" in page
    assert "mp2-index" not in market_pulse.render(market_pulse.build_pulse(board, None, None, [], ""))
