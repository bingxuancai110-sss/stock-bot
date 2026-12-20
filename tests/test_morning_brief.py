import morning_brief as mb


def series(start, end, n=22):
    return [(f"2026/12/{i + 1:02d}", start + (end - start) * i / (n - 1)) for i in range(n)]


def quotes():
    def q(label, pct, close, s):
        return {"label": label, "close": close, "pct": pct, "series": s}
    return {"^SOX": q("費半", 1.3, 5000, series(4800, 5000)), "^IXIC": q("那斯達克", 1.1, 19000, series(18500, 19000)),
            "^GSPC": q("S&P 500", 0.7, 6000, series(5900, 6000)), "^DJI": q("道瓊", 0.4, 44000, series(44500, 44000)),
            "TSM": q("台積電 ADR", 2.1, 200, series(190, 200)), "^VIX": q("VIX", -3.0, 14.0, series(18, 14)),
            "^TNX": q("10Y", -0.5, 4.18, series(4.3, 4.18)), "DX-Y.NYB": q("DXY", -0.1, 103.6, series(104, 103.6)),
            "BZ=F": q("Brent", 0.8, 74.2, series(70, 74.2)),
            "^TWII": q("加權指數", 0.6, 23000, series(22500, 23000)), "2330.TW": q("台股 2330", 1.0, 1100, series(1050, 1100))}


def sheet():
    return mb.render_sheet({"quotes": quotes(), "us_date": "12/19", "today": "12/22（週一）",
                            "futures": {"net": -8420, "change": 1250, "day": "2026/12/19",
                                        "series": [(f"2026/11/{i + 1:02d}", (-1) ** i * 3000 - 5000 + i * 50) for i in range(30)]},
                            "fx": {"rate": 31.42, "pct": -0.1, "series": series(31.8, 31.42)}})


def test_sheet_is_charts_without_mood_or_individual_stocks():
    html = sheet()
    assert html.count("<svg") >= 11
    assert "台灣加權指數" in html and "台積電 ADR 與台股走勢對照" in html
    assert "近一個月走勢對照" in html and "12/19 收盤" in html
    assert "外資台指期淨部位" in html and "-8,420 口" in html and "美元／台幣" in html
    for word in ("開盤偏", "氣氛", "鴻海", "持股", "除息", "買進", "賣出"):
        assert word not in html


def test_up_is_red_and_down_is_green():
    up = mb.area_chart(series(100, 110))
    down = mb.area_chart(series(110, 100))
    assert mb.UP in up and mb.DN not in up.split("</defs>")[1]
    assert mb.DN in down and mb.UP not in down.split("</defs>")[1]


def test_charts_survive_short_or_missing_data():
    assert mb.area_chart([]) == "" and mb.area_chart([("2026/12/01", 1.0)]) == ""
    assert mb.bar_chart([]) == "" and mb.compare_chart([("x", [])]) == ""
    assert mb.area_chart([("2026/12/01", 5.0), ("2026/12/02", 5.0)]).startswith("<svg")


def test_vix_reference_line_and_empty_quotes():
    assert "stroke-dasharray" in mb.area_chart(series(18, 14), ref=20.0, ref_label="20")
    assert mb.render_sheet({"quotes": {}}) == ""


def test_placeholder_shell():
    loading = mb.placeholder()
    assert 'id="mb-open"' in loading and "data-mb-loaded" not in loading
    ready = mb.placeholder("<p>x</p>")
    assert 'data-mb-loaded="1"' in ready and "<p>x</p>" in ready


def flows():
    days = [f"2026/12/{i + 1:02d}" for i in range(10)]
    return {"turnover": [(f"2026/11/{i + 1:02d}", 6000 + i * 100) for i in range(22)],
            "inst": [(d, {"foreign": 50 - i * 12, "trust": 5.0, "dealer": -3.0, "total": 52 - i * 12}) for i, d in enumerate(days)],
            "margin": [(d, 4200 + i * 3) for i, d in enumerate(days)]}


def test_money_section_charts_and_colors():
    html = mb.render_sheet({"quotes": quotes(), "flows": flows()})
    assert "資金面" in html and "三大法人合計買賣超" in html and "全市場成交金額" in html and "融資餘額" in html
    assert "外資累計" in html and "虛線＝近一個月平均" in html and "證交所" in html
    assert mb.render_sheet({"quotes": quotes(), "flows": {}}).count("資金面") == 0


def test_focus_section_lists_stocks_events_and_news_without_advice():
    import morning_focus as mf
    rows = [("2330", "2026-12-18", "台積電", 3000, 500, -100), ("2317", "2026-12-18", "鴻海", -9000, 0, 0),
            ("2454", "2026-12-18", "聯發科", 100, 0, 0), ("0050", "2026-12-18", "元大台灣50", 999, 0, 0)]
    day, buys, sells = mf.inst_money_board(rows, {"2330": 1000.0, "2317": 200.0, "2454": 1500.0}, {"2330": "台積電"})
    assert day == "2026-12-18" and buys[0]["code"] == "2330" and round(buys[0]["amt"], 1) == 34.0
    assert sells[0]["code"] == "2317" and round(sells[0]["amt"], 1) == -18.0
    assert all(b["code"] != "0050" for b in buys)
    events = [{"kind": "material", "code": "2330", "name": "台積電", "day": "2026-12-19", "time": "09:30", "title": "公告董事會決議" },
              {"kind": "material", "code": "9999", "day": "2026-12-19", "title": "不在排名內"},
              {"kind": "insider", "code": "2330", "day": "2026-12-19", "title": "董監轉讓"}]
    picked = mf.pick_events(events, {"2330": 1}, "2026-12-17")
    assert [e["code"] for e in picked] == ["2330"] and picked[0]["kind"] == "material"
    focus = {"day": "2026-12-18", "value": [{"code": "2330", "name": "台積電", "value": 5e10, "pct": 1.2}],
             "inst_day": day, "buys": buys, "sells": sells,
             "lock": [{"code": "2330", "name": "台積電", "streak": 4, "lots": 9000}],
             "us": [("輝達 NVDA", 1.5)], "events": picked,
             "news": [{"title": "聯準會議息", "source": "X", "link": "https://example.com/a"}]}
    html = mb.render_sheet({"quotes": quotes(), "focus": focus})
    for text in ("昨天資金動向", "成交金額最大", "三大法人買超最多", "三大法人賣超最多", "連買 4 天",
                 "輝達 NVDA", "重大訊息與新聞", "公告董事會決議", "聯準會議息", "不是買賣建議"):
        assert text in html
    assert 'rel="noopener noreferrer"' in html and "不在排名內" not in html
    assert "建議買進" not in html and mb.render_sheet({"quotes": quotes(), "focus": {}}).count("昨天資金動向") == 0
