"""單檔日線共用與備份：同時要只抓一次，行情來源拒絕時用上次存的。"""
import datetime as dt
from pathlib import Path
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import daily_bars  # noqa: E402
import wb_kline  # noqa: E402


def _stock(n=80, last=dt.date(2026, 12, 22)):
    closes = [100 + i * .5 for i in range(n)]
    return {"code": "2330", "closes": closes, "opens": [c - .5 for c in closes], "highs": [c + 1 for c in closes],
            "lows": [c - 1 for c in closes], "volumes": [1_234_567 + i for i in range(n)],
            "close_dates": [last - dt.timedelta(days=n - 1 - i) for i in range(n)], "close": closes[-1]}


def _bars(fetch, saved=None, ttl=600):
    store = {} if saved is None else saved
    return daily_bars.DailyBars(fetch, store.get, lambda code, text, day: store.__setitem__(code, text), lambda: ttl), store


def test_pack_round_trip_draws_the_same_kline():
    stock = _stock()
    back = daily_bars.unpack("2330", daily_bars.pack(stock))
    for key in ("closes", "opens", "highs", "lows", "volumes", "close_dates"):
        assert back[key] == stock[key]
    assert back["saved"] and round(back["pct"], 3) == round((139.5 / 139 - 1) * 100, 3)
    first, second = (wb_kline.build_payload(s, [], "radar") for s in (stock, back))
    assert first == second


def test_bad_or_short_backups_are_ignored():
    assert daily_bars.unpack("2330", None) is None
    assert daily_bars.unpack("2330", "x;2026-12-22,1,1,1,1,1") is None
    assert daily_bars.pack({"closes": [1, 2], "close_dates": ["2026-12-22"]}) == ""


def test_simultaneous_requests_share_one_fetch():
    calls = []

    def fetch(code):
        calls.append(code)
        time.sleep(.1)
        return _stock()
    bars, _ = _bars(fetch)
    got = []
    threads = [threading.Thread(target=lambda: got.append(bars.get("2330"))) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert calls == ["2330"] and len(got) == 4 and all(got)
    bars.get("2330")
    assert len(calls) == 1


def test_falls_back_to_the_saved_copy_and_does_not_hammer():
    calls = []

    def refused(code):
        calls.append(code)
        return None
    bars, _ = _bars(refused, {"2330": daily_bars.pack(_stock())})
    assert bars.get("2330")["saved"] and bars.get("2330")["closes"][-1] == 139.5
    assert len(calls) == 1  # 剛被拒絕，短時間內不再問
    assert bars.get("1101") is None  # 沒有備份就老實說沒有


def test_success_is_saved_once_a_day_and_recovers_after_failure(monkeypatch):
    saves, answers = [], [None, _stock(), _stock()]
    bars = daily_bars.DailyBars(lambda code: answers.pop(0), lambda code: None, lambda *a: saves.append(a), lambda: 0)
    assert bars.get("2330") is None
    monkeypatch.setattr(daily_bars, "RETRY_AFTER", 0)
    assert not bars.get("2330").get("saved") and not bars.get("2330").get("saved")
    time.sleep(.05)
    assert [s[2] for s in saves] == ["2026-12-22"]


def test_fetch_error_uses_backup():
    def boom(code):
        raise OSError("x")
    bars, _ = _bars(boom, {"2330": daily_bars.pack(_stock())})
    assert bars.get("2330")["saved"]
