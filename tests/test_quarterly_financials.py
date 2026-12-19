"""季報 EPS 與三率：累計數換算單季、公告期限、畫面。"""
from datetime import date

import quarterly_financials as qf

PAGE = """<table class='hasBorder'><tr class='tblHead'><th>公司<br>代號</th><th>公司名稱</th><th>營業收入</th>
<th>營業毛利（毛損）淨額</th><th>營業利益（損失）</th><th>淨利（淨損）歸屬於母公司業主</th><th>基本每股盈餘（元）</th></tr>
<tr><td>2330</td><td>台積電</td><td>1,000</td><td>600</td><td>500</td><td>400</td><td>15.50</td></tr></table>
<table class='hasBorder'><tr class='tblHead'><th>公司<br>代號</th><th>公司名稱</th><th>利息淨收益</th>
<th>本期稅後淨利（淨損）</th><th>基本每股盈餘（元）</th></tr>
<tr><td>2881</td><td>富邦金</td><td>9</td><td>100</td><td>8.80</td></tr></table>"""


def test_parse_report_reads_both_industry_layouts():
    rows = qf.parse_report(PAGE)
    assert rows["2330"] == [1000, 600, 500, 400, 15.5]
    assert rows["2881"] == [None, None, None, 100, 8.8]


def test_single_quarters_subtract_cumulative_and_skip_gaps():
    cum = {(114, 1): [100, 50, 40, 30, 1.0], (114, 2): [250, 120, 90, 70, 2.5],
           (114, 4): [600, 300, 200, 150, 5.0]}
    out = qf.single_quarters(cum)
    assert out[0] == (114, 1, [100, 50, 40, 30, 1.0])
    assert out[1][2] == [150, 70, 50, 40, 1.5]
    assert len(out) == 2  # 缺 Q3 時 Q4 無法換算，不顯示


def test_periods_follow_filing_deadlines():
    assert qf.periods_back(date(2026, 11, 14))[0] == (115, 2)
    assert qf.periods_back(date(2026, 11, 15))[0] == (115, 3)
    assert qf.periods_back(date(2026, 3, 1))[0] == (114, 3)
    assert qf.periods_back(date(2026, 4, 1))[0] == (114, 4)


def test_margins_and_render():
    assert qf.margins([200, 100, 50, 40, 2.0]) == {"eps": 2.0, "gross": 50.0, "op": 25.0, "net": 20.0}
    quarters = [(115, s, [100 * s, 50 * s, 30 * s, 20 * s, 1.0 * s]) for s in (1, 2, 3)]
    page = qf.render(quarters)
    assert "最新單季 EPS" in page and "3.00 元" in page and "毛利率" in page and "26Q3" in page
    fin = qf.render([(115, 1, [None, None, None, 100, 1.2]), (115, 2, [None, None, None, 90, 1.1])])
    assert "毛利率" not in fin.split("qf-legend")[0]
    assert "整理中" in qf.render([])
