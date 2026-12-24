from datetime import datetime
from types import SimpleNamespace

import pytest

import live_quotes as lq

NOW = datetime(2026, 12, 24, 9, 45, tzinfo=lq._TZ)


def item(symbol, price, before, at):
    return {"symbol": symbol, "response": [{"meta": {"symbol": symbol, "regularMarketPrice": price,
            "chartPreviousClose": before, "regularMarketTime": int(at.timestamp())}}]}


def payload(*items):
    return {"spark": {"result": list(items)}}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    lq._CACHE.clear()
    lq._FAILED["at"] = 0.0
    clock = SimpleNamespace(now=NOW.timestamp())
    monkeypatch.setattr(lq.time, "time", lambda: clock.now)
    return clock


def test_only_todays_trades_count():
    got = lq.parse(payload(item("3105.TWO", 519, 518, NOW.replace(minute=22)),
                           item("6614.TW", 85.4, 83.5, NOW.replace(day=23, hour=13, minute=30)),
                           {"symbol": "1111.TW", "response": []}), NOW)
    assert list(got) == ["3105"]
    assert got["3105"]["at"] == "09:22" and not got["3105"]["final"] and round(got["3105"]["pct"], 2) == 0.19


def test_close_is_final_even_for_a_stock_that_last_traded_in_the_morning():
    morning = payload(item("1111.TW", 20, 20, NOW))
    assert not lq.parse(morning, NOW.replace(hour=13, minute=45))["1111"]["final"]
    assert lq.parse(morning, NOW.replace(hour=14, minute=5))["1111"]["final"]
    assert lq.parse(payload(item("1111.TW", 20, 20, NOW.replace(hour=13, minute=30))), NOW.replace(hour=13, minute=52))["1111"]["final"]


def test_one_request_for_the_page_then_cached(clean):
    calls = []

    def get(url, params, **_):
        calls.append(params["symbols"])
        return SimpleNamespace(raise_for_status=lambda: None,
                               json=lambda: payload(item("3105.TWO", 519, 518, NOW)))
    markets = {"3105": "上櫃", "6614": "上市"}
    assert list(lq.fetch(["3105", "6614", "9999"], markets, get, NOW)) == ["3105"]
    assert calls == ["3105.TWO,6614.TW,9999.TW,9999.TWO"]
    lq.fetch(["3105", "6614"], markets, get, NOW)
    assert len(calls) == 1
    clean.now += lq.KEEP + 1
    lq.fetch(["3105"], markets, get, NOW)
    assert len(calls) == 2


def test_failure_keeps_the_last_price_and_backs_off(clean):
    def ok(*_, **__):
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload(item("3105.TWO", 519, 518, NOW)))
    calls = []

    def broken(*_, **__):
        calls.append(1)
        raise OSError("down")
    lq.fetch(["3105"], {"3105": "上櫃"}, ok, NOW)
    clean.now += lq.KEEP + 1
    for _ in range(3):
        assert lq.fetch(["3105"], {"3105": "上櫃"}, broken, NOW)["3105"]["price"] == 519
    assert len(calls) == 1
