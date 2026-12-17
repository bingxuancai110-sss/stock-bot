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

def test_progress_stream_waits_for_sources_and_handles_missing_data():
    import json
    from flask import Flask, Response, stream_with_context
    from stock_compare import comparison_stream
    app = Flask(__name__)
    def broken():
        raise ValueError('fixture')
    @app.get('/compare')
    def compare():
        def build(results):
            assert results == [{"a":1}, {}, {}]
            return Response("比較結果")
        return Response(stream_with_context(comparison_stream(
            [('行情',lambda:{"a":1}), ('營收',dict), ('法人',broken)],build)))
    with app.test_client() as client:
        rows = [json.loads(chunk) for chunk in client.get('/compare',buffered=False).response]
        assert len(rows[0]['labels']) == 4
        assert [r['state'] for r in rows[1:3]] == ['active','active']
        assert {r['step']:r['state'] for r in rows[1:]} == {0:'done',1:'empty',2:'failed',3:'done'}
        assert rows[-1]['html'] == '比較結果'


def test_daily_and_valuation_charts():
    from stock_compare import daily_moves, valuation_chart
    items=[dict(name='A',slot=0,code='a',pe=12),dict(name='B',slot=1,code='b',pe=-2)]
    prices={c:dict(close_dates=['2026-01-05','2026-01-06','2026-01-07'],closes=[10,10,8]) for c in ['a','b']}
    html=daily_moves(items,prices)+valuation_chart(items)
    assert '漲 0　平 1　跌 1' in html and '-20.00%' in html
    assert '12.00 倍' in html and '-2.00 倍' not in html


def test_risk_panels_peak_recovery_and_flat_series():
    from stock_compare import risk_lab
    items = [dict(name=c, code=c, slot=i) for i,c in enumerate('AB')]
    dates = [f'2026-01-{i:02d}' for i in range(1,12)]
    prices = {'A':dict(close_dates=dates, closes=[100,80]+[100]*9),
              'B':dict(close_dates=dates, closes=[100]*11)}
    html = risk_lab(items, prices)
    assert '-20.00%' in html and '+25.00%' in html
    assert 'data-chart="map"' in html and 'data-chart="dip"' in html
    prices['B']['closes'][0] = None
    assert 'data-chart="map"' not in risk_lab(items, prices)


def test_comparison_breakdown_missing_zero_and_signed_values():
    from stock_compare import fund_lab, growth_lab
    items = [dict(name='A',detail=('2026-01-01','2026-01-10',8,-12345,10,0,0,None),
                  vol_ratio=1.5,period='202601',mom=-4.5)]
    html = fund_lab(items)
    assert '已收錄 8 日' in html and '-12,345' in html and '未取得' in html
    assert '>+0<' in html and '>—<' in html
    html = growth_lab(items)
    assert '+50.0%' in html and '-4.5%' in html and '202601' in html

def test_daily_institutions_align_by_date_and_preserve_gaps():
    from stock_compare import daily_institutions
    items = [dict(code="1234", name="A", detail=(None,)*8+([["2026-11-03", -7, 0, None, -7]],)),
             dict(code="2345", name="B", detail=(None,)*8+([["2026-11-02", 5, 2, 3, 0]],))]
    html = "".join(daily_institutions(items))
    assert html.index("11/03") < html.index("11/02")
    assert 'class="fall">-7</td><td class="">—' in html
    assert 'class="">—</td><td class="rise">+5' in html
    assert '>0</td>' in html and html.count('<table') == 4


def test_signed_svg_directions_and_no_relationship():
    from stock_compare import _signed_bars, context_cards
    items = [dict(name=c,code=c,slot=i) for i,c in enumerate("AB")]
    html = _signed_bars(items, [-100,50], "{:+,}")
    assert 'x="0.000" y="6" width="50.000"' in html
    assert 'x="50.000" y="6" width="25.000"' in html
    prices = {c:dict(close_dates=["2026-01-01","2026-01-02"],closes=[9,10]) for c in "AB"}
    assert "走勢有多像" not in context_cards(items, prices)


def test_comparison_groups_default_and_consistent_details():
    from stock_compare import comparison_groups
    items = [dict(name=c, code=c, slot=i, detail=(None,)*8+(
        [["2026-01-07", 10, 11, 12, -13]],)) for i,c in enumerate("AB")]
    prices = {c:dict(close_dates=["2026-01-05","2026-01-06","2026-01-07"],
                     closes=[10,11,9]) for c in "AB"}
    html = comparison_groups(items, prices)
    assert 'type="radio"' not in html
    for key in ('trend','risk','fund','finance'):
        assert f'href="#compare-{key}"' in html and f'id="compare-{key}"' in html
    assert html.count('<details class="pair-more" open>') == 5
    assert html.count('逐日明細 · ') == 4
    assert '逐日明細 · 外資' in html.split('data-chart="foreign"')[1].split('data-chart="trust"')[0]
    assert 'data-chart="days"' in html and '區間位置與均線距離' in html
