import stock_page as sp


def test_head_and_factors():
    h = sp.head("台積電", "2330", 2125.0, 1.67, "12/18 收盤", (2000, 18.4))
    assert "台積電" in h and "持有" in h and "▲1.67%" in h
    f = sp.factors(64, [("成長", 82, 100), ("估值", 30, 100)])
    assert "sp-fr" in f and "64" in f


def test_inst_chart_and_fund_cards():
    rows = [(f"2026-12-{20 - i:02d}", 1000 * (-1) ** i, 200, -50, 1150) for i in range(20)]
    html = sp.inst_chart(rows)
    assert "<svg" in html and "外資 近 5 日" in html
    assert "整理中" in sp.inst_chart([])
    rev = [(f"2026{m:02d}", 2_000_000 + m * 50_000, 20.0 + m) for m in range(1, 13)]
    quarters = [(115 - 2 + i // 4, i % 4 + 1, [1000, 500, 400, 350, 5.0 + i]) for i in range(8)]
    out = sp.render_fund(rev, quarters)
    assert "月營收" in out and "每股盈餘 EPS" in out and "三率" in out and "年增" in out
    assert "整理中" in sp.render_fund([], [])
