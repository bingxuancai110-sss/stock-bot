import re

import etf_zone

CATS = [("market", "市值型"), ("other", "其他")]


def row(code, **values):
    return {"code": code, "name": "名" + code, "return_pct": 5, "market_return_pct": 2, "excess_pct": 3, "score": 50, **values}


def payload(rows):
    return {"market_data_date": "2026-12-22", "categories": {"short": {"market": rows}, "long": {}}}


def codes(html):
    return re.findall(r'<span class="ez-name"><b>[^<]*</b><small>(\w+)</small>', html)


def test_sorts_by_chosen_column_and_keeps_missing_last_without_rank():
    rows = [row("A", score=None), row("B", score=10), row("C", score=90)]
    entries = etf_zone.order_rows(rows, [("D", {"name": "新上市"})], "score", True)
    assert [(entry[0], entry[1]) for entry in entries] == [(1, "C"), (2, "B"), (None, "A"), (None, "D")]
    assert [entry[1] for entry in etf_zone.order_rows(rows, [], "score", False)] == ["B", "C", "A"]


def test_only_ten_rows_are_open_and_rest_is_folded():
    rows = [row(f"{i:04d}", score=100 - i) for i in range(13)]
    html = etf_zone.render(CATS, "market", [], payload(rows))
    assert "看其餘 3 檔" in html
    head, rest = html.split('<details class="ez-rest">')
    assert len(codes(head)) == 10 and len(codes(rest)) == 3
    assert etf_zone.visible_codes("market", [], payload(rows), "short", "score", True) == codes(head)


def test_dividend_text_never_shows_missing_as_zero():
    assert etf_zone.dividend_text({"distribution_annualized_yield_pct": 7.26}, {}) == "7.3%"
    assert etf_zone.dividend_text({}, {"distribution_policy": "non_distributing"}) == "不配息"
    assert etf_zone.dividend_text({"distribution_status": "partial"}, {}) == "未滿一年"
    assert etf_zone.dividend_text({}, {}) == "—"


def test_products_are_listed_even_without_ranking():
    html = etf_zone.render(CATS, "other", [("00865B", {"name": "短債<b>"})], None, quotes={"00865B": {"close": 51.3, "pct": -.1}})
    assert codes(html) == ["00865B"] and "51.30" in html and "短債&lt;b&gt;" in html
    assert "分數怎麼算" not in html and "ez-chip " not in html
