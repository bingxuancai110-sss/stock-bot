from datetime import timedelta, datetime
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
        got = lq.fetch(["3105"], {"3105": "上櫃"}, broken, NOW)["3105"]
        assert got["price"] == 519 and got["kind"] == "delay"
    assert len(calls) == 1
    clean.now += lq.OLD         # 一直抓不到就不能再說「約慢 20 分鐘」
    assert lq.fetch(["3105"], {"3105": "上櫃"}, broken, NOW)["3105"]["kind"] == "old"


def fugle_row(code, now, **more):
    return dict(code=code, price=110.0, reference_price=100.0, time=int(now.timestamp() * 1e6),
                observed_at=now.timestamp() * 1000, closed=False, limit_up=110.0, limit_down=90.0, **more)


def test_fugle_quote_uses_the_official_limit_price():
    got = lq.from_fugle(fugle_row("3105", NOW))
    assert (got["lim"], got["at"], got["kind"], got["final"]) == ("up", "09:45", "now", False)


def service(monkeypatch, snapshot, status=200):
    import fugle_background as fb
    calls = []

    class Session:
        def get(self, url, **_):
            code = url.rsplit("/", 1)[1]
            calls.append(code)
            body = {"symbol": code, "date": NOW.date().isoformat(), "referencePrice": 100,
                    "lastTrade": {"price": 101, "time": int(NOW.timestamp() * 1e6)}}
            return SimpleNamespace(status_code=status, headers={}, json=lambda: body, raise_for_status=lambda: None)
    collector = fb.Collector("key", session=Session(), clock=lambda: 1000.0)
    return fb.BackgroundService("me", collector, holdings=None, load=lambda _: snapshot, save=None, lease=None), collector, calls


def test_open_list_gets_live_prices_for_the_owner_only(monkeypatch):
    snapshot = {"trading_date": NOW.date().isoformat(), "quotes": {"2308": fugle_row("2308", NOW)}}
    svc, _, calls = service(monkeypatch, snapshot)
    assert svc.quotes("someone", ["2308", "3105"], NOW) == {} and calls == []
    assert set(svc.quotes("me", ["2308", "3105"], NOW)) == {"2308", "3105"} and calls == ["3105"]
    svc.quotes("me", ["2308", "3105"], NOW)
    assert calls == ["3105"]


def test_open_list_never_eats_the_holdings_budget(monkeypatch):
    svc, collector, calls = service(monkeypatch, {})
    collector._cycle_size = 11
    codes = [str(1000 + n) for n in range(60)]
    assert len(svc.quotes("me", codes, NOW)) == 44 and len(calls) == 44
    svc.quotes("me", codes, NOW)
    assert len(calls) == 44


def test_open_list_stops_asking_after_a_refusal(monkeypatch):
    svc, collector, calls = service(monkeypatch, {}, status=429)
    assert svc.quotes("me", ["3105"], NOW) == {}
    svc.quotes("me", ["6614"], NOW)
    assert calls == ["3105"]


def test_over_budget_keeps_the_recent_fugle_price_and_takes_turns(monkeypatch):
    svc, collector, calls = service(monkeypatch, {})
    collector._cycle_size = 11
    codes = [str(1000 + n) for n in range(60)]
    first = svc.quotes("me", codes, NOW)                        # 44 檔拿到，其餘交給 Yahoo
    assert len(first) == 44 and set(codes[44:]).isdisjoint(first)
    collector._clock = lambda: 1061.0                           # 下一分鐘
    second = svc.quotes("me", codes, NOW + timedelta(seconds=61))
    assert set(codes[44:]) <= set(calls[44:])                   # 上次沒輪到的這次一定有抓
    assert not any(second[code].get("stale") for code in codes[44:])
    assert len(second) == 60
    stale = [code for code in codes if second[code].get("stale")]
    assert len(stale) == 16 and lq.from_fugle(second[stale[0]])["kind"] == "old"


def test_refused_requests_fall_back_to_the_recent_price_then_yahoo(monkeypatch):
    svc, collector, _ = service(monkeypatch, {})
    svc.quotes("me", ["3105"], NOW)
    collector._extra_cooldown = 9999.0                                # 富果回 429 之後
    assert svc.quotes("me", ["3105"], NOW + timedelta(seconds=90))["3105"]["stale"]
    assert svc.quotes("me", ["3105"], NOW + timedelta(seconds=200)) == {}


@pytest.mark.parametrize("status", [429, 403])
def test_a_refused_list_lookup_never_pauses_the_holdings(monkeypatch, status):
    svc, collector, calls = service(monkeypatch, {}, status=status)
    assert svc.quotes("me", ["3105"], NOW) == {}
    result = collector.collect(["2308"], NOW)                   # 持股那一輪照樣去問
    assert calls == ["3105", "2308"] and result["requested"] == 1


def test_lists_leave_room_for_holdings_before_the_first_cycle(monkeypatch):
    svc, _, calls = service(monkeypatch, {})
    svc.quotes("me", [str(1000 + n) for n in range(60)], NOW)
    assert len(calls) == 25                                     # 55 扣掉替持股留的 30


def test_a_long_list_leaves_room_for_the_single_stock_page(monkeypatch):
    svc, collector, calls = service(monkeypatch, {})
    collector._cycle_size = 11
    listed = svc.quotes("me", [str(1000 + n) for n in range(60)], NOW, bulk=True)
    assert len(listed) == 36                                    # 55 - 持股 11 - 保留 8
    assert set(svc.quotes("me", ["2301"], NOW)) == {"2301"}     # 之後開個股頁照樣即時
