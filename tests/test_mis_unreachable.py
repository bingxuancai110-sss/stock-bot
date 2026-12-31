"""收盤後證交所即時行情連不上時，不能每一檔都再等一次（12/28 排行榜因此算了 18 分鐘）。"""
import os
from datetime import datetime
from unittest.mock import Mock, patch

import pytest
import requests

os.environ.setdefault("DATABASE_URL", "postgresql://test@127.0.0.1:1/test")
with patch("psycopg2.pool.AbstractConnectionPool.__init__", return_value=None):   # 只為了能匯入，測試不連資料庫
    import stock_quotes as sq

NOW = datetime(2026, 12, 28, 14, 5, tzinfo=sq.TW_TZ)
CODES = ["2330", "2308", "2454", "3661", "6669", "8996"]


@pytest.fixture
def mis(monkeypatch):
    session = Mock()
    monkeypatch.setattr(sq, "_twse_mis_session", lambda: session)
    monkeypatch.setattr(sq, "taiwan_now", lambda: NOW)
    monkeypatch.setattr(sq, "taiwan_today", lambda: NOW.date())
    monkeypatch.setattr(sq, "_taiwan_post_close", lambda *a: True)
    monkeypatch.setattr(sq, "_realtime_cache", {})
    monkeypatch.setattr(sq, "_TWSE_MIS_CACHE", {"day": None, "at": 0, "data": {}, "failure_at": 0, "unreachable_at": 0, "down_at": 0})
    monkeypatch.setattr(sq.time, "sleep", lambda s: None)
    monkeypatch.setattr(sq.daily_gaps, "fill", lambda *a, **k: {})
    monkeypatch.setattr(sq.daily_gaps, "last_session", lambda *a, **k: {})
    bars = [int(NOW.timestamp()) - 86400 * i for i in (4, 3, 0)]
    quote = {k: [100.0, 101.0, 102.0] for k in ("open", "high", "low", "close")}
    yahoo = Mock(status_code=200)
    yahoo.json.return_value = {"chart": {"result": [{
        "meta": {"regularMarketPrice": 102.0, "chartPreviousClose": 100.0}, "timestamp": bars,
        "indicators": {"quote": [{**quote, "volume": [1000, 1000, 1000]}]}}]}}
    monkeypatch.setattr(sq.requests, "get", lambda *a, **k: yahoo)
    return session


def test_unreachable_mis_is_not_retried_for_every_stock(mis):
    mis.get.side_effect = requests.exceptions.ConnectionError("down")
    sq._fetch_twse_mis_quotes(CODES, ".TW")
    tried = mis.get.call_count
    rows = [sq.get_realtime_stock(code, "1y", market_suffix=".TW") for code in CODES]
    assert mis.get.call_count == tried
    assert [row["close"] for row in rows] == [102.0] * len(CODES)


def test_reachable_mis_still_fills_missing_stocks_one_by_one(mis):
    mis.get.return_value.json.return_value = {"rtcode": "0000", "msgArray": []}
    sq._fetch_twse_mis_quotes(CODES, ".TW")
    tried = mis.get.call_count
    sq.get_realtime_stock("2330", "1y", market_suffix=".TW")
    assert mis.get.call_count > tried


def test_unreachable_mark_expires(mis, monkeypatch):
    mis.get.side_effect = requests.exceptions.ConnectionError("down")
    sq._fetch_twse_mis_quotes(["2330"], ".TW")
    assert sq._mis_recently_unreachable()
    later = sq.time.time() + sq._TWSE_MIS_UNREACHABLE_SECONDS + 1
    monkeypatch.setattr(sq.time, "time", lambda: later)
    assert not sq._mis_recently_unreachable()


@pytest.fixture
def clock(mis, monkeypatch):
    """盤中，時間由測試撥。"""
    at = [1_800_000_000.0]
    monkeypatch.setattr(sq, "_taiwan_post_close", lambda *a: False)
    monkeypatch.setattr(sq.time, "time", lambda: at[0])
    return at


def poll():
    return sq._fetch_twse_mis_quotes(["2330"], ".TW", quick_mode=True)


@pytest.mark.parametrize("error", [requests.exceptions.ConnectionError, requests.exceptions.ReadTimeout])
def test_intraday_polling_waits_minutes_after_mis_is_down(mis, clock, error):
    mis.get.side_effect = error("down")
    poll()
    assert mis.get.call_count == 2
    clock[0] += 299
    poll()
    assert mis.get.call_count == 2
    clock[0] += 2
    poll()   # 只探一次，不再重試
    assert mis.get.call_count == 3


def test_polling_returns_to_normal_once_mis_answers(mis, clock):
    mis.get.side_effect = requests.exceptions.ConnectionError("down")
    poll()
    clock[0] += 301
    mis.get.side_effect = None
    mis.get.return_value.json.return_value = {"rtcode": "0000", "msgArray": [
        {"c": "2330", "ex": "tse", "d": "20261228", "t": "10:00:00", "z": "110", "y": "100"}]}
    assert poll()["2330"]["close"] == 110
    tried = mis.get.call_count
    clock[0] += 6
    poll()
    assert mis.get.call_count == tried + 1


def test_closing_prices_do_not_wait_minutes(mis, clock, monkeypatch):
    mis.get.side_effect = requests.exceptions.ConnectionError("down")
    poll()
    monkeypatch.setattr(sq, "_taiwan_post_close", lambda *a: True)
    clock[0] += 31
    poll()
    assert mis.get.call_count == 3
