from stock_compare import parse_codes, controls, common_prices, trend, flows


def test_individual_slots_and_legacy_bookmarks():
    assert parse_codes(["2330", "2454", "", "2330"], str.upper) == ["2330", "2454"]
    assert parse_codes(["2330 2454,00981a"], str.upper) == ["2330", "2454", "00981A"]
    assert parse_codes(["23302454", "bad", "123"], str.upper) == []
    assert len(parse_codes(["2330,2454,2317,2308,2331"], str.upper)) == 4
    html = controls(["2330"], [("2330", "A&B")])
    assert html.count('name="codes"') == 4 and 'A&amp;B' in html and 'aria-pressed="true"' in html


def test_only_common_valid_dates_and_real_drawdown():
    items = [dict(code=c, slot=i, name=c) for i,c in enumerate(["2330","2454"])]
    dates = ["2026-01-05","2026-01-06","2026-01-07","2026-01-08"]
    prices = {"2330": dict(close_dates=dates,closes=[100,120,0,90]),
              "2454": dict(close_dates=dates,closes=[40,40,50,40])}
    assert len(common_prices(items,prices)) == 3
    html = trend(items,prices)
    assert "-25.00%" in html and "-10.00%" in html and "10.00</b>" in html
    prices["2454"]["closes"] = [None,0,None,40]
    assert "<svg" not in trend(items,prices)


def test_flows_preserve_missing_and_zero():
    html = flows([dict(name='A',cum_lots=v) for v in [None,0,500,-250]])
    assert '>—</b>' in html and '>0</b>' in html
    assert 'width:50.000%' in html and 'width:25.000%' in html

def test_relationship_and_insufficient_samples():
    from stock_compare import relationship
    values = list(range(10))
    assert round(relationship(values, values), 5) == 1
    assert round(relationship(values, values[::-1]), 5) == -1
    assert relationship(values, [0]*10) is None
    assert relationship(values[:9], values[:9]) is None
