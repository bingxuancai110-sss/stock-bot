"""黑馬／雷達內頁 K 線的判讀：每個訊號都要由日線與法人資料算出來。"""
import datetime as dt
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import wb_kline


def _stock(closes, vols=None, highs=None, lows=None):
    day, dates = dt.date(2026, 1, 1), []
    while len(dates) < len(closes):
        if day.weekday() < 5:
            dates.append(day)
        day += dt.timedelta(days=1)
    opens = [closes[0]] + list(closes[:-1])
    return {"closes": list(closes), "opens": opens, "close_dates": dates,
            "highs": highs or [max(a, b) for a, b in zip(opens, closes)],
            "lows": lows or [min(a, b) for a, b in zip(opens, closes)],
            "volumes": vols or [1000] * len(closes)}


def _check(payload, title):
    return next(c for c in payload["checks"] if title in c["title"])


def test_breakout_needs_volume_to_count():
    closes = [100 - (i % 7) for i in range(100)] + [105]
    loud = wb_kline.build_payload(_stock(closes, [1000] * 100 + [3000]), [], "radar")
    quiet = wb_kline.build_payload(_stock(closes, [1000] * 101), [], "radar")
    assert _check(loud, "突破前高")["ok"] and "3.0 倍" in _check(loud, "突破前高")["text"]
    assert loud["verdict"].startswith("帶量突破前高")
    assert _check(quiet, "突破前高")["ok"]
    assert quiet["verdict"].startswith("突破前高，量能普通")
    assert loud["level"]["price"] == 100 and loud["marks"][0]["i"] == len(loud["c"]) - 1


def test_twenty_day_high_is_not_called_unbroken():
    closes = [100] * 50 + [130] + [100 - (i % 7) for i in range(40)] + [105]
    data = wb_kline.build_payload(_stock(closes, [1000] * len(closes)), [], "radar")
    assert data["verdict"].startswith("創 20 日新高，離 60 日最高還差 23.8%")


def test_failed_breakout_is_not_marked():
    closes = [100 - (i % 7) for i in range(100)] + [105, 96]
    data = wb_kline.build_payload(_stock(closes, [1000] * 100 + [3000, 1000]), [], "radar")
    assert data["marks"] == [] and not _check(data, "突破前高")["ok"]


def test_institutional_run_counts_back_from_latest_known_day():
    stock = _stock([100 + i * .1 for i in range(100)])
    days = [str(d) for d in stock["close_dates"]]
    # 今天（最後一根）還沒有法人資料，連買要從前一天往回數
    inst = list(zip(days[-6:-1], [-50, 10, 20, 30, 40]))
    data = wb_kline.build_payload(stock, inst, "blackhorse")
    assert data["run"]["days"] == 4 and data["run"]["total"] == 100
    assert data["d"][data["run"]["i"]] == days[-5] and data["d"][data["run"]["to"]] == days[-2]
    assert data["verdict"].startswith("法人連買 4 天")
    assert data["inst"][-1] is None


def test_selling_run_and_missing_institutional_data():
    stock = _stock([100.0 + i % 3 for i in range(100)])
    days = [str(d) for d in stock["close_dates"]]
    sold = wb_kline.build_payload(stock, [(d, -5) for d in days[-4:]], "blackhorse")
    assert sold["run"]["days"] == -4 and sold["verdict"].startswith("法人連賣 4 天")
    assert not sold["checks"][0]["ok"]
    empty = wb_kline.build_payload(stock, [], "blackhorse")
    assert empty["verdict"].startswith("尚無法人資料")


def test_gap_uses_average_including_today():
    closes = [100.0] * 99 + [120.0]
    data = wb_kline.build_payload(_stock(closes), [], "radar")
    assert data["gap20"] == round((120 / 101 - 1) * 100, 1)


def test_new_listing_and_short_history():
    assert wb_kline.build_payload(_stock([10.0] * 20), [], "radar") is None
    assert wb_kline.build_payload(None, [], "radar") is None
    for n in (25, 30, 59, 61):
        for mode in ("radar", "blackhorse"):
            data = wb_kline.build_payload(_stock([10 + i * .1 for i in range(n)]), [], mode)
            assert len(data["checks"]) == 5
            json.dumps(data, allow_nan=False)
    young = wb_kline.build_payload(_stock([10 + i * .1 for i in range(30)]), [], "blackhorse")
    assert not _check(young, "站上季線")["ok"]


def test_series_lengths_match_and_wiring():
    data = wb_kline.build_payload(_stock([50 + (i % 11) for i in range(200)]), [], "radar")
    assert {len(data[k]) for k in ("d", "o", "h", "l", "c", "v", "vma", "ma5", "ma20", "ma60",
                                   "k", "kd", "dif", "dea", "hist", "inst")} == {wb_kline.VIEW_BARS}
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "/static/workbench-kline.js?v=" in source
    assert '@app.route("/web/api/workbench/kline")' in source


def test_new_indicators_on_a_steady_climb():
    # 每天漲 1 元、高低各離收盤 0.5：ATR = 1.5 元、只有買方力道、RSI 滿檔
    closes = [100.0 + i for i in range(100)]
    data = wb_kline.build_payload(_stock(closes, highs=[c + .5 for c in closes], lows=[c - .5 for c in closes]), [], "radar")
    assert data["pdi"][-1] == round(100 / 1.5, 1) and data["mdi"][-1] == 0 and data["adx"][-1] == 100
    assert data["atr"][-1] == round(1.5 / 199 * 100, 2) and data["rsi"][-1] == 100
    assert data["bias"][-1] == round((199 / 189.5 - 1) * 100, 1)
    assert data["obv"][-1] - data["obv"][-2] == 1000
    tones = {item["name"]: item["tone"] for item in data["readings"]}
    assert tones["均線排列"] == tones["OBV 能量潮"] == tones["DMI 趨勢"] == "up"
    assert tones["RSI"] == tones["KD"] == "warn"


def test_readings_turn_bearish_and_skip_what_cannot_be_computed():
    falling = wb_kline.build_payload(_stock([200.0 - i for i in range(100)]), [], "blackhorse")
    tones = {item["name"]: item["tone"] for item in falling["readings"]}
    assert tones["均線排列"] == tones["DMI 趨勢"] == tones["OBV 能量潮"] == "down"
    short = wb_kline.build_payload(_stock([50.0 + i % 3 for i in range(26)]), [], "radar")
    assert "均線排列" not in {item["name"] for item in short["readings"]}  # 沒有季線就不判斷排列


def test_every_reading_has_a_chart_and_loading_text_is_shown():
    js = (ROOT / "static/workbench-kline.js").read_text(encoding="utf-8")
    data = wb_kline.build_payload(_stock([100.0 + i % 9 for i in range(120)]), [], "radar")
    assert len(data["readings"]) == 9
    for item in data["readings"]:
        assert f"'{item['chart']}'" in js
    assert "K 線正在載入中" in js


def test_cached_quote_only_fills_in_when_fresh():
    import threading
    from main_function_loader import functions_tree
    now = dt.datetime(2026, 12, 22, 10, 0, 0)
    quote = {"close": 10, "close_date": "20261222", "has_live_trade_price": True}
    saved = {"1111": {**quote, "fetched_at": "2026-12-22 09:59:00"},
             "2222": {**quote, "fetched_at": "2026-12-22 09:10:00"},
             "3333": {**quote, "fetched_at": "2026-12-22 09:10:00", "close_is_final": True},
             "4444": {**quote, "fetched_at": "2026-12-22 09:59:00", "close_date": "20261221"}}
    env = {
        "taiwan_today": now.date, "taiwan_now": lambda: now, "timedelta": dt.timedelta,
        "_realtime_cache_lock": threading.Lock(), "_TWSE_MIS_CACHE": {"data": saved}}
    exec(compile(functions_tree(["_cached_mis_quotes"]), "main.py", "exec"), env)
    assert set(env["_cached_mis_quotes"](["1111", "2222", "3333", "4444", "5555"])) == {"1111", "3333"}


def test_script_version_is_the_same_everywhere():
    # App 換頁不重載程式，版本對不上時內頁會自己補載；三個地方必須同號
    import re
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    js = (ROOT / "static/workbench-kline.js").read_text(encoding="utf-8")
    version = re.search(r"const VERSION = (\d+);", js)[1]
    assert re.findall(r"/static/workbench-kline\.js\?v=(\d+)", source) == [version]
    assert re.findall(r"var WBK_V=(\d+);", source) == [version]
    assert "version: VERSION" in js


def test_every_indicator_is_explained():
    import re
    js = (ROOT / "static/workbench-kline.js").read_text(encoding="utf-8")
    guide = js[js.index("const GUIDE = {"):js.index("function sketch(")]
    data = wb_kline.build_payload(_stock([100.0 + i % 9 for i in range(120)]), [], "radar")
    for item in data["readings"]:
        entry = re.search(r"\n    %s: \{short: '[^']+', what: '[^']+', how: \[" % item["chart"], guide)
        assert entry, item["chart"]


def test_stock_page_mode_is_about_the_price_only():
    # 法人在個股概況另有一列，這裡不再重複；支撐壓力畫在圖上也給數字
    closes = [100.0 + i for i in range(80)]
    days = [(dt.date(2026, 9, 1) + dt.timedelta(days=i)).isoformat() for i in range(80)]
    stock = {"close_dates": days, "opens": closes, "highs": [c + 1 for c in closes], "lows": [c - 1 for c in closes],
             "closes": closes, "volumes": [1_000_000] * 80, "support": 170.0, "resistance": None}
    data = wb_kline.build_payload(stock, [(d, 100) for d in days[-10:]], "stock")
    assert "法人" not in data["verdict"] and all("法人" not in c["title"] for c in data["checks"]) and len(data["checks"]) == 4
    assert data["levels"] == {"support": 170.0, "resistance": None} and [line["text"] for line in data["lines"]] == ["支撐 170"]
