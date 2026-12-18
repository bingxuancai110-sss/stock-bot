"""野村／安聯 file a basket under the day it applies to; it lists the previous close's holdings."""
from datetime import date, timedelta

import etf_issuer_holdings as h


def previous_weekday(day):
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def fake_nomura(posted_until):
    """Baskets exist for every weekday up to `posted_until`; each lists the prior weekday's close."""
    asked = []

    def request(url, payload=None, **kw):
        basket = date.fromisoformat(payload["Date"])
        asked.append(basket)
        if basket.weekday() >= 5 or basket > posted_until:
            return {"Entries": None}
        held = previous_weekday(basket)
        return {"Entries": {"CNavDtStr": held.strftime("%Y/%m/%d"), "CAnceTotalAv": "1000",
                            "Stocks": [{"CStockCode": "2330", "CStockName": "台積電",
                                        "CQuantity": "1,000", "CWeightsPct": "60"},
                                       {"CStockCode": "2454", "CStockName": "聯發科",
                                        "CQuantity": "500", "CWeightsPct": "38"}]}}
    return request, asked


def test_nomura_returns_todays_holdings_once_the_next_basket_is_posted(monkeypatch):
    request, asked = fake_nomura(posted_until=date(2026, 12, 21))  # Friday 12/18 → Monday's basket is up
    monkeypatch.setattr(h, "request", request)
    monkeypatch.setattr(h, "decode", lambda data: data)
    snapshot = h.nomura("00980A", "主動野村臺灣優選", date(2026, 12, 18))
    assert snapshot["day"] == "2026-12-18"
    assert asked == [date(2026, 12, 21)]


def test_nomura_falls_back_to_the_latest_basket_before_it_is_posted(monkeypatch):
    request, asked = fake_nomura(posted_until=date(2026, 12, 18))
    monkeypatch.setattr(h, "request", request)
    monkeypatch.setattr(h, "decode", lambda data: data)
    snapshot = h.nomura("00980A", "主動野村臺灣優選", date(2026, 12, 18))
    assert snapshot["day"] == "2026-12-17"
    assert asked[:3] == [date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)]


def test_dated_backfill_matches_the_basket_filed_the_next_trading_day(monkeypatch):
    request, _ = fake_nomura(posted_until=date(2026, 12, 21))
    monkeypatch.setattr(h, "request", request)
    monkeypatch.setattr(h, "decode", lambda data: data)
    for day in ("2026-12-11", "2026-12-14", "2026-12-17"):
        assert h.fetch_dated_holdings("00980A", "主動野村臺灣優選", day)["day"] == day


def test_basket_dates_skip_weekends_and_cover_a_short_holiday():
    friday = date(2026, 12, 18)
    assert h.basket_dates(friday, exact=True) == [date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)]
    later = h.basket_dates(friday)
    assert later[:3] == h.basket_dates(friday, exact=True) and later[3] == friday


def test_daily_fetch_fills_the_trading_day_it_skipped(monkeypatch):
    """Tonight 野村 jumps from 12/16 straight to 12/18; 12/17 must still be saved."""
    from datetime import datetime
    import active_etf_tracker as tracker

    def snap(day):
        return {"day": day, "source": h.NOMURA + "/ETFWEB", "unit": "shares", "net_assets": 1.0,
                "rows": {"2330": {"code": "2330", "name": "台積電", "shares": 1.0, "weight": 99.0}}}

    asked = []
    monkeypatch.setattr(h, "fetch_issuer", lambda code, name, today: snap("2026-12-18"))
    monkeypatch.setattr(h, "fetch_dated_holdings", lambda code, name, day: asked.append(day) or snap(day))
    old = {"history": [{**snap("2026-12-15"), "obtained_at": "x"}, {**snap("2026-12-16"), "obtained_at": "y"}]}
    saved = {}
    tracker.ISSUER_CACHE.pop("00980A", None)
    history = tracker.fetch_holdings("00980A", datetime.fromisoformat("2026-12-18T17:00:00+08:00"),
                                     lambda key: {"payload": old}, lambda key, value, **kw: saved.update(value) or True,
                                     refresh=True, name="主動野村臺灣優選")
    assert [item["day"] for item in history] == ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]
    assert asked == ["2026-12-17"]
    assert all(item.get("obtained_at") for item in history)
    assert saved["history"] == history


def test_no_backfill_when_the_previous_day_is_already_saved():
    import active_etf_tracker as tracker
    known = {"2026-12-17": {}, "2026-12-18": {}}
    assert tracker.skipped_dated_days("00980A", "主動野村臺灣優選", "2026-12-18", known) == []
    assert tracker.skipped_dated_days("00981A", "主動統一台股增長", "2026-12-18", {"2026-12-10": {}, "2026-12-18": {}}) == []
