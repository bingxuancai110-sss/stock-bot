from types import SimpleNamespace

import stock_profile as sp
from industry_map import Group, industry_id


def _stock(closes):
    return {"closes": closes, "highs": [c * 1.01 for c in closes], "lows": [c * 0.99 for c in closes],
            "volumes": [1000] * (len(closes) - 1) + [2000], "close_dates": [f"d{i}" for i in range(len(closes))]}


def test_technicals_and_stats_on_rising_series():
    closes = [100 + i for i in range(260)]
    t = sp.technicals(_stock(closes))
    assert t["align"] == "多頭排列" and t["rsi"] == 100.0 and t["k"] > 70
    assert round(t["vol_ratio"], 2) == 2.0
    st = sp.price_stats(_stock(closes))
    assert st["up_days"] == 20 and st["mdd"] == 0 and st["m5"] > 0
    assert "多頭排列" in sp.render_tech(t) and "近 20 日漲跌日" in sp.render_moves(st)


def test_industry_view_ranks_group_and_lists_peers():
    stocks = {"A": ("甲", "上市", "半導體"), "B": ("乙", "上市", "半導體"), "C": ("丙", "上市", "半導體"),
              "D": ("丁", "上市", "航運"), "E": ("戊", "上市", "航運"), "F": ("己", "上市", "航運")}
    groups = {}
    for code, (_, _, label) in stocks.items():
        groups.setdefault(industry_id(label), Group(label, label, "industry", {})).members[code] = None
    cat = SimpleNamespace(stocks=stocks, groups=groups)
    def day(pct_semi, pct_ship):
        q = {c: [pct_semi if stocks[c][2] == "半導體" else pct_ship, 100.0, 1, 1, 1000 + i] for i, c in enumerate(stocks)}
        return {"day": "2026-12-18", "quotes": q, "benchmark": 0.5}
    days = [day(1, -1) for _ in range(25)]
    view = sp.industry_view(cat, days, "B", {"A": {"pe": 20}})
    assert view["label"] == "半導體" and view[1]["rank"] == 1 and view[1]["total"] == 2
    assert {p["code"] for p in view["peers"]} == {"A", "B", "C"}
    html = sp.render_industry(view)
    assert "第 1 / 2" in html and "20.0" in html
