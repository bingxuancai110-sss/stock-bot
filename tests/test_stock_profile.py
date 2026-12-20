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


def test_kline_overlays_hidden_until_toggled_and_patterns_detected():
    import stock_profile as sp
    # 造一段：先跌、出現錘子、再漲
    closes, opens, highs, lows = [], [], [], []
    price = 100.0
    for i in range(60):
        o = price
        price = price * (0.99 if i < 30 else 1.01)
        closes.append(price); opens.append(o)
        highs.append(max(o, price) * 1.002); lows.append(min(o, price) * 0.998)
    # 第 31 根：錘子（長下影線、小實體）
    opens[30], closes[30], highs[30], lows[30] = 74.0, 74.2, 74.25, 71.0
    stock = {"closes": closes, "opens": opens, "highs": highs, "lows": lows,
             "volumes": [1000] * 60, "close_dates": [f"2026-10-{(i % 28) + 1:02d}" for i in range(60)]}
    k = sp.kline_data(stock)
    assert any(p[1] == "ham" for p in k["marks"]["pat"])
    html = sp.render_tech(sp.technicals(stock), k)
    assert 'id="spk-sr"' in html and 'class="ov o-res"' in html and 'id="spk-none" checked' in html
    assert "近期訊號" in html and 'class="spk-sg" for="spk-s0"' in html and "錘子" in html
    assert 'class="ov o-s0"' in html  # 每筆訊號各有自己的標記圖層，預設隱藏
    assert "#spk-s0:checked~.spx-kbox .o-s0{display:inline}" in sp.SPX_CSS
    assert "#spk-sr:checked~.spx-kbox .o-res{display:inline}" in sp.SPX_CSS
    assert "#spk-sr:checked~.spk-cards [data-for=sr]{display:block}" in sp.SPX_CSS
    assert ".spk-svg .ov,.spx-kbox .spk-sub{display:none}" in sp.SPX_CSS


def test_zoom_view_slices_window_and_keeps_signal_numbers():
    import stock_profile as sp
    n = 90
    k = {"dates": [f"2026-01-{i % 28 + 1:02d}" for i in range(n)], "o": list(range(n)), "h": list(range(n)), "l": list(range(n)),
         "c": list(range(n)), "v": [1] * n, "vma": [1] * n, "bias": [0] * n, "rsi": [50] * n,
         "ma": {5: [1] * n}, "boll": ([1] * n,) * 3, "kd": ([1] * n,) * 2, "macd": ([1] * n,) * 3,
         "marks": {"cross": [(80, 1)], "kdx": [(10, 1)], "brk": [], "spike": [(85, 2.5)], "gap": [(88, 1, 2, None, 1)], "pat": []}}
    sigs = [{"j": 88, "name": "a"}, {"j": 10, "name": "b"}]
    kz, zs, ok = sp.zoom_view(k, sigs)
    assert len(kz["c"]) == sp.ZOOM_BARS and ok == [0]
    assert zs[0]["j"] == 88 - (n - sp.ZOOM_BARS) and zs[1].get("skip")
    assert kz["marks"]["kdx"] == [] and kz["marks"]["gap"][0][0] == 88 - (n - sp.ZOOM_BARS)
