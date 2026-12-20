import morning_brief as mb


def quotes(sox=1.3, ixic=1.1, gspc=0.7, tsm=2.1):
    def q(label, pct, close=100.0):
        return {"label": label, "close": close, "pct": pct}
    return {"^SOX": q("費半", sox), "^IXIC": q("那斯達克", ixic), "^GSPC": q("S&P 500", gspc),
            "^DJI": q("道瓊", 0.4), "TSM": q("台積電 ADR", tsm), "^VIX": q("VIX", -3.0, 14.0),
            "^TNX": q("10Y", -0.5, 4.18), "DX-Y.NYB": q("DXY", -0.1, 103.6), "BZ=F": q("Brent", 0.8, 74.2)}


def test_mood_labels_follow_fixed_formula():
    assert mb.mood({"^SOX": 2.0, "^IXIC": 1.5, "^GSPC": 1.0, "TSM": 2.5})[1] == "偏多"
    assert mb.mood({"^SOX": 0.5, "^IXIC": 0.5, "^GSPC": 0.5, "TSM": 0.5})[1] == "小幅偏多"
    assert mb.mood({"^SOX": 0.1, "^IXIC": -0.1, "^GSPC": 0.0, "TSM": 0.0})[1] == "震盪"
    assert mb.mood({"^SOX": -0.6, "^IXIC": -0.6, "^GSPC": -0.6, "TSM": -0.6})[1] == "小幅偏空"
    assert mb.mood({"^SOX": -2.0, "^IXIC": -2.0, "^GSPC": -2.0, "TSM": -2.0})[1] == "偏空"


def test_mood_reweights_missing_and_handles_all_missing():
    assert mb.mood({"^SOX": 2.0})[0] == 2.0
    assert mb.mood({}) is None
    assert mb.mood({"^SOX": None}) is None


def test_pointer_is_clamped():
    assert mb.mood({"^SOX": 50})[2] == 94.0
    assert mb.mood({"^SOX": -50})[2] == 6.0


def test_sheet_has_market_info_and_no_individual_stocks():
    html = mb.render_sheet({"quotes": quotes(), "us_date": "12/19", "today": "12/22（週一）",
                            "futures": {"net": -8420, "change": 1250, "day": "2026/12/19"},
                            "fx": {"rate": 31.42, "pct": -0.1}})
    assert "今天開盤偏多" in html and "12/19 收盤" in html
    assert "外資台指期淨部位" in html and "-8,420 口" in html and "美元／台幣" in html
    assert "不是預測" in html
    for word in ("鴻海", "持股", "除息", "買進", "賣出"):
        assert word not in html


def test_sheet_empty_without_quotes_and_color_convention():
    assert mb.render_sheet({"quotes": {}}) == ""
    html = mb.render_sheet({"quotes": quotes(sox=-2, ixic=-2, gspc=-2, tsm=-2)})
    assert "今天開盤偏空" in html and "mb-dn" in html


def test_placeholder_shell():
    loading = mb.placeholder()
    assert 'id="mb-open"' in loading and "data-mb-loaded" not in loading
    ready = mb.placeholder("<p>x</p>")
    assert 'data-mb-loaded="1"' in ready and "<p>x</p>" in ready
