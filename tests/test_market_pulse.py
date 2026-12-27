"""今日頁大盤多空儀表：只讀公開資料，估算點數要算得對。"""
import market_pulse


def test_taifex_csv_keeps_only_foreign_txf_net_oi():
    text = ("日期,商品名稱,身份別,多方交易口數,多空未平倉口數淨額\n"
            "2026/12/17,臺股期貨,外資及陸資,1,-101935\n"
            "2026/12/18,臺股期貨,自營商,1,-2171\n"
            "2026/12/18,臺股期貨,外資及陸資,1,-104631\n")
    assert market_pulse.parse_taifex_csv(text) == [("2026/12/17", -101935), ("2026/12/18", -104631)]


def _row(close, change, market="上市", name="X"):
    return {"name": name, "close": close, "change": change, "market": market}


def test_contribution_uses_previous_cap_weight_and_skips_otc():
    rows = {"A": _row(110, 10, name="甲"), "B": _row(90, -10, name="乙"), "C": _row(50, 5, market="上櫃")}
    shares = {"A": 100, "B": 100, "C": 1000}
    out = {code: pts for code, _, pts in market_pulse.index_contributions(rows, shares, 20000)}
    # 前一日市值各半，A 漲 10%→ +1000 點，B 跌 10% → -1000 點
    assert round(out["A"]) == 1000 and round(out["B"]) == -1000 and "C" not in out


def test_live_quotes_use_close_cap_and_realtime_pct():
    rows = {"A": _row(100, 0), "B": _row(100, 0)}
    live = {"A": {"close": 102, "previous_close": 100}}
    out = market_pulse.index_contributions(rows, {"A": 1, "B": 1}, 10000, live=live)
    assert [(c, round(p)) for c, _, p in out] == [("A", 100)]


def test_render_shows_each_part_and_fx_direction():
    pulse = market_pulse.build_pulse(
        {"day": "2026-12-18", "up": 900, "down": 800, "count": 1850},
        {"day": "2026/12/18", "net": -104631, "change": -2696},
        {"rate": 32.5, "change": 0.1, "pct": 0.3},
        [("2330", "台積電", 50.0), ("1303", "南亞", -20.0)], "12/18 收盤")
    page = market_pulse.render(pulse)
    assert "上漲 900" in page and "平 150" in page and "下跌 800" in page
    assert "<small>淨空</small><span data-mp2-count=\"104631\">104,631</span> 口" in page
    assert "台積電 <span class=\"mp2-up\">▲50.0" in page and "南亞 <span class=\"mp2-down\">▼20.0" in page
    assert "台幣貶值" in page
    assert "讀不到" in market_pulse.render(market_pulse.build_pulse(None, None, None, [], ""))


def test_tiles_open_trend_charts_and_weights_not_links():
    import market_pulse as mp
    pulse = {"breadth": None,
             "futures": {"day": "2026-12-18", "net": -104631, "change": -2696,
                         "series": [("2026/12/%02d" % d, -100000 - d * 100) for d in range(1, 19)]},
             "fx": {"rate": 33.071, "change": -0.028, "series": [("2026/12/%02d" % d, 33 + d / 100) for d in range(1, 19)]},
             "lift": [("2330", "台積電", 12.3)] * 5, "drag": [("2317", "鴻海", -3.1)] * 5, "contrib_label": "12/18"}
    out = mp.render(pulse)
    assert 'for="mp2-ck-f"' in out and 'class="mp2-panel mp2-pf"' in out and "<svg class=\"mp2-chart\"" in out
    assert 'for="mp2-ck-x"' in out and 'class="mp2-panel mp2-px"' in out
    assert "<a " not in out
    assert out.count('class="mp2-wr"') == 5


def test_placeholder_inlines_prepared_body_and_marks_it_loaded():
    import market_pulse
    empty = market_pulse.placeholder_html()
    assert "正在讀取大盤多空資料" in empty and "data-mp2-inline" not in empty
    ready = market_pulse.placeholder_html('<div class="mp2-top">OK</div>')
    assert "OK" in ready and "data-mp2-loaded" in ready and "data-mp2-inline" in ready
    assert "正在讀取" not in ready


def test_mis_live_falls_back_to_last_trade_when_z_is_dash():
    payload = {"msgArray": [
        {"c": "2330", "d": "20261221", "y": "2125.0", "z": "-", "t": "09:52:00", "trade": {"z": "2170.0000"}},
        {"c": "2317", "d": "20261221", "y": "200", "z": "205", "t": "09:52:00"},
        {"c": "2454", "d": "20261221", "y": "1000", "z": "-", "t": "09:00:00"},          # 還沒成交
        {"c": "2308", "d": "20261218", "y": "100", "z": "101", "t": "13:30:00"},         # 不是今天
    ]}
    out = market_pulse.parse_mis_live(payload, "20261221")
    assert set(out) == {"2330", "2317"} and out["2330"]["close"] == 2170.0 and out["2330"]["previous_close"] == 2125.0


def test_intraday_shows_only_weights_until_close_data_complete():
    pulse = market_pulse.build_pulse(
        {"day": "2026-12-18", "up": 9, "down": 8, "count": 20},
        {"day": "2026/12/18", "net": -5, "change": 1}, {"rate": 33.0, "change": 0.1, "pct": 0.3},
        [("2330", "台積電", 5.0)], "盤中 09:52", asof="09:52:30", in_session=True)
    page = market_pulse.render(pulse)
    assert "權值股對指數貢獻" in page and "台積電" in page and "資料時間 09:52:30" in page
    for hidden in ("mp2-gauge", "上漲", "外資台指期", "美元兌台幣", "12/18"):
        assert hidden not in page
    pulse["in_session"] = False
    full = market_pulse.render(pulse)
    assert "外資台指期" in full and "美元兌台幣" in full and "上漲" in full


def test_intraday_without_live_weights_shows_retry_note_not_old_data():
    pulse = market_pulse.build_pulse({"day": "2026-12-18", "up": 9, "down": 8, "count": 20}, None, None, [], "", in_session=True)
    assert "暫時讀不到" in market_pulse.render(pulse) and "上漲" not in market_pulse.render(pulse)


def test_live_quotes_retry_and_keep_last_good_ones():
    market_pulse._live_sticky.update(day="", quotes={})
    calls = []

    def flaky(symbols):
        calls.append(symbols)
        if len(calls) == 1:
            raise TimeoutError
        codes = [s.split("_")[1][:-3] for s in symbols.split("|")]
        return {"rtcode": "0000", "msgArray": [
            {"c": c, "d": "20261221", "y": "100", "z": "101", "t": "10:40:00"} for c in codes]}

    assert set(market_pulse.fetch_live_quotes(flaky, ["2330", "2317"], "20261221")) == {"2330", "2317"}

    def down(symbols):
        raise TimeoutError
    # 這次整批失敗，仍沿用 10 分鐘內抓到的
    assert set(market_pulse.fetch_live_quotes(down, ["2330", "2317"], "20261221")) == {"2330", "2317"}


def test_foreign_futures_steps_back_when_the_end_date_is_a_holiday():
    from datetime import date

    class Reply:
        def __init__(self, ok):
            self.ok = ok
            self.content = ("日期,商品名稱,身份別,多空未平倉口數淨額\n"
                            "2026/12/24,臺股期貨,外資及陸資,-99484\n").encode("big5")

        def raise_for_status(self):
            if not self.ok:
                raise RuntimeError("HTTP error")

    class Http:
        def post(self, url, data, **kwargs):
            return Reply(data["queryEndDate"] != "2026/12/25")

    data = market_pulse.fetch_foreign_futures(Http(), date(2026, 12, 27))
    assert data["day"] == "2026/12/24" and data["net"] == -99484
