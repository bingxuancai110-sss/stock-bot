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
    assert _check(loud, "帶量突破前高")["ok"] and "3.0 倍" in _check(loud, "帶量突破前高")["text"]
    assert loud["verdict"].startswith("帶量突破前高")
    assert not _check(quiet, "帶量突破前高")["ok"]
    assert quiet["verdict"].startswith("突破前高，但量能普通")
    assert loud["level"]["price"] == 100 and loud["marks"][0]["i"] == len(loud["c"]) - 1


def test_failed_breakout_is_not_marked():
    closes = [100 - (i % 7) for i in range(100)] + [105, 96]
    data = wb_kline.build_payload(_stock(closes, [1000] * 100 + [3000, 1000]), [], "radar")
    assert data["marks"] == [] and not _check(data, "帶量突破前高")["ok"]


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
