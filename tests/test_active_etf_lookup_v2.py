from datetime import date, timedelta

from active_etf_cost_ledger import comparable_quote, compare_positions, estimated_cost
from active_etf_lookup import analyse, lookup_matches, render_lookup
from notification_center import notification_id


def test_missing_snapshot_and_undisclosed_position_are_distinct():
    stock = {"3443": {"shares": 2_000, "weight": 3.1}}
    assert compare_positions(stock, None, "3443", True) is None
    assert compare_positions(stock, {}, "3443", True) == -2_000
    assert compare_positions(stock, stock, "3443", False) is None


def test_suspected_corporate_actions_are_excluded():
    assert comparable_quote([0, 100], [1, 101])
    assert not comparable_quote([0, 100], [0, 50])
    assert not comparable_quote([0, 100, 0, 0, 30_000], [0, 100, 0, 0, 60_000])
    assert not comparable_quote([0, 100], [1, 109])
    assert not comparable_quote(None, [0, 100])


def test_cost_ledger_requires_an_observed_zero_and_resets_after_gap():
    days = ["2026-10-01", "2026-10-02", "2026-10-05", "2026-10-06", "2026-10-07"]
    quotes = {day: [0, 100, 1_000, 101_000] for day in days}
    first = {"3443": {"shares": 1_000}}
    increased = {"3443": {"shares": 2_000}}
    history = dict(zip(days, [{}, first, increased, increased, first]))
    assert estimated_cost(days, history, quotes, "3443")[:2] == (101, days[1])
    assert estimated_cost(days[1:], history, quotes, "3443")[0] is None
    history.pop(days[3])
    assert estimated_cost(days, history, quotes, "3443")[0] is None


def test_lookup_coverage_and_periods_keep_missing_values():
    start = date(2026, 12, 10)
    days = [(start - timedelta(days=i)).isoformat() for i in range(61)]
    products = {"00981A": {"name": "主動統一"}, "00406A": {"name": "主動中信"}, "00416A": {"name": "主動台新"}}
    position = {"3443": {"shares": 2200, "weight": 3.1}}
    histories = {"00981A": {days[0]: position, days[1]: {}}, "00406A": {days[1]: position}}
    quotes = {days[0]: [0, 100], days[1]: [0, 100]}
    holders, same_day, daily, current = analyse(products, histories, days, quotes, "3443")
    assert len(holders) == 2 and len(same_day) == current == 1
    assert daily[0]["net"] == 2200 and daily[0]["compared"] == 1
    assert daily[1]["net"] is None and daily[-1]["total"] is None
    output = render_lookup(products, histories, days, "3443", names={"3443": "創意電子"}, quotes=quotes)
    assert all(label in output for label in (
        "籌碼總覽", "持有分布", "異動追蹤", "經理人動向", "沿用上次", "未取得持股資料",
        "哪幾檔 ETF 持有最多？", "可比 1／5 日", "增持 · 1 檔 ETF", "減持 · 0 檔 ETF",
    ))
    assert output.count('class="lookup-roster" data-v2-roster') == 1
    assert "當日 尚未揭露" in output
    assert "共 2.2 張" in output
    assert "holding=3443" in output


def test_search_matches_and_notice_identity():
    matches = lookup_matches({"3443": "創意電子", "2330": "台積電", "9999": "創意電機"}, "3443")
    assert matches == [("3443", "創意電子")]
    first = {"title": "創意", "event_key": "3443", "detail": "1 檔增持"}
    later = {**first, "detail": "2 檔增持"}
    assert notification_id("2026-12-10", "etf_lookup", first) == notification_id("2026-12-10", "etf_lookup", later)


def test_lookup_route_returns_holdings_when_market_archives_are_missing(monkeypatch):
    import html
    import json
    import re
    import zlib
    from datetime import datetime
    from urllib.parse import urlencode

    from flask import Flask, abort, make_response, request

    import active_etf_tracker
    from industry_map import ARCHIVE_PREFIX
    from main_function_loader import functions_tree

    app = Flask(__name__)
    day, prior = "2026-12-10", "2026-12-09"
    product = {"00981A": {"name": "主動統一台股增長", "kind": "台股"}}
    holdings = {"00981A": {day: {"3443": {"shares": 150_000, "weight": 3.56}}}}
    live_quote = {"payload": {"day": day, "quotes": {"3443": {
        "close_is_final": True, "close_date": day, "close": 6720, "pct": 0,
    }}}}
    monkeypatch.setattr(active_etf_tracker, "dashboard", lambda *args, **kwargs: {"products": product})
    namespace = dict(abort=abort, request=request, make_response=make_response,
                     html=html, re=re, zlib=zlib, urlencode=urlencode,
                     wants_fragment=lambda: True, taiwan_now=lambda: datetime.fromisoformat(day),
                     _industry_expected_close=lambda now: day, _active_etf_target_day=lambda now: day,
                     _active_etf_previous_day=lambda current: (date.fromisoformat(current) - timedelta(days=1)).isoformat(),
                     _load_shared_data_snapshot=lambda key, **options: live_quote if key == "official_daily_close_quotes:twse" else None,
                     _save_shared_data_snapshot=lambda *args, **kwargs: None,
                     _load_shared_data_snapshots_bulk=lambda keys, **opts: {
                         key: {"data_date": prior, "payload": {"packed": "broken archive"}}
                         if key == f"{ARCHIVE_PREFIX}twse:{prior}" else None for key in keys},
                     ACTIVE_ETF_SYNC_STATUS="sync", ACTIVE_ETF_HOLDINGS_MAX_AGE=86400,
                     _etf_lookup_names=lambda: {"3443": "創意電子"}, get_user_watchlist=lambda uid: [],
                     _active_etf_lookup_disclosures=lambda *args: holdings,
                     respond_page=lambda title, body, view: body)
    exec(compile(functions_tree({"_etf_lookup_market", "web_active_etf"}), "main.py", "exec"), namespace)
    app.add_url_rule("/web/active-etf", view_func=lambda: namespace["web_active_etf"]("test-user"))
    response = app.test_client().get("/web/active-etf?view=lookup&fragment=1&q=3443")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "3443 創意電子" in page and "150 張" in page
    data = json.loads(html.unescape(re.search(r'data-v2-data="([^"]+)"', page)[1]))
    assert data["daily"][0]["close"] == 6720
    assert data["daily"][0]["net"] is None


def test_dashboard_adjusted_flows_distinguish_issuance_exit_and_missing_prices():
    from active_etf_metrics import adjusted_quantity, comparable_change, estimate_price

    before = {"3443": {"shares": 10_000, "weight": 2}}
    after = {"3443": {"shares": 12_000, "weight": 2.2}}
    first = [0, 100, 0, 0, 900_000]
    current = [5, 105, 100, 10_300, 900_000]
    change = comparable_change(before, after, "3443", first, current, 1000, 1200)
    assert change["raw"] == 2000 and change["adjusted"] == 0 and change["rawAmount"] == 206000
    assert change["priceSource"] == "當日成交均價"
    assert adjusted_quantity(10_000, 20_000, 1000, 2000) is None
    assert available_metric_when_units_missing(before, after, first, current)
    assert comparable_change(before, {}, "3443", first, current)["status"] == "完全退出"
    assert comparable_change(before, None, "3443", first, current) is None
    assert comparable_change(before, after, "3443", first, [0, 50, 100, 5_000, 1_800_000]) is None
    assert estimate_price([1, 101]) == (101, "當日正式收盤")


def available_metric_when_units_missing(before, after, first, current):
    from active_etf_metrics import comparable_change

    change = comparable_change(before, after, "3443", first, current, 1000, None)
    return change["raw"] == 2000 and change["adjusted"] is None and change["adjustedAmount"] is None


def test_official_nav_stays_available_without_matching_close(monkeypatch):
    from datetime import datetime
    import active_etf_tracker as tracker

    day, prior = "2026-12-11", "2026-12-10"
    listings = {"00981A": {"market": "上市"}, "00998A": {"market": "上櫃"}}
    closing = {code: {"day": day, "close": 20} for code in listings}
    monkeypatch.setattr(tracker, "read_catalog", lambda today: {"00981A": listings["00981A"]})
    monkeypatch.setattr(tracker, "read_tpex_catalog", lambda today: {"00998A": listings["00998A"]})
    monkeypatch.setattr(tracker, "saved_market_quotes", lambda reader, market, basis:
                        {code: closing[code] for code, item in listings.items() if item["market"] == ("上市" if market == "twse" else "上櫃")})
    monkeypatch.setattr(tracker, "read_nav", lambda now: {code: {"day": day, "nav": 99} for code in listings})
    monkeypatch.setattr(tracker, "read_sitca_nav", lambda today, products: {
        ("00981A", day): {"day": day, "nav": 19, "source": tracker.SITCA_NAV},
        ("00998A", prior): {"day": prior, "nav": 18, "source": tracker.SITCA_NAV},
    })
    result = tracker.refresh_dashboard(datetime.fromisoformat(day), lambda key, max_age_seconds=None: None, lambda *args, **kw: False, day)
    assert len(result["products"]) == 2
    assert result["published_nav"]["00998A"]["day"] == prior
    assert "00998A" not in result["history"]
    assert result["history"]["00981A"][0]["nav"] == 19


def test_active_etf_discovery_includes_new_listings_before_quotes_and_retries_failed_market(monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace

    import requests

    import active_etf_tracker as tracker

    day, prior = "2026-12-11", "2026-12-10"
    now = datetime.fromisoformat(day + "T09:05:00")
    elapsed = 1000
    calls = []
    prior_quote = {"day": prior, "close": 20}
    prior_nav = {"day": prior, "nav": 19}
    saved = {"products": {"00998A": {"market": "上櫃"}}, "close_day": prior,
             "quotes": {"00998A": prior_quote}, "published_nav": {"00998A": prior_nav}}

    def read(key, max_age_seconds=None):
        assert key == tracker.KEY
        return {"payload": saved}

    def write(key, payload, *, data_date, source_meta):
        nonlocal saved
        assert key == tracker.KEY and data_date == prior
        assert source_meta["catalog"] == [tracker.CATALOG, tracker.TPEX_CATALOG]
        saved = payload
        return True

    def fetch(url):
        calls.append(url)
        if url == tracker.CATALOG:
            return SimpleNamespace(json=lambda: [
                {"基金代號": "00423A", "基金簡稱": "主動統一測試", "基金類型": "主動式", "上市日期": "20261211"},
                {"基金代號": "00424A", "基金類型": "主動式", "上市日期": "20261214"},
                {"基金代號": "00425A", "基金類型": "被動式", "上市日期": "20261211"},
            ])
        if elapsed == 1000:
            raise requests.Timeout()
        return SimpleNamespace(json=lambda: {"data": [
            {"stockNo": "00998A", "stockName": "主動復華金融股息", "listingDate": "20260415"},
            {"stockNo": "00426D", "stockName": "主動統一測試債", "listingDate": "20261211"},
        ]})

    monkeypatch.setattr(tracker, "fetch", fetch)
    monkeypatch.setattr(tracker, "CACHE", {"at": 0, "data": {}})
    monkeypatch.setattr(tracker, "monotonic", lambda: elapsed)
    monkeypatch.setattr(tracker, "_catalog_checked_at", 0)
    assert "00423A" in tracker.refresh_catalog(now, read, write)
    assert set(saved["products"]) == {"00423A", "00998A"}
    assert saved["quotes"] == {"00998A": prior_quote}
    assert saved["published_nav"] == {"00998A": prior_nav}
    assert not tracker.catalog_is_current(saved["catalog_checked"], day)
    assert "行情待更新" in tracker.render_list(saved)
    tracker.refresh_catalog(now, read, write)
    assert calls == [tracker.CATALOG, tracker.TPEX_CATALOG]

    elapsed += tracker.CATALOG_RETRY_SECONDS
    assert "00426D" in tracker.refresh_catalog(now, read, write)
    assert tracker.catalog_is_current(saved["catalog_checked"], day)
    assert saved["products"]["00426D"]["market"] == "上櫃"
    assert saved["products"]["00426D"]["kind"] == "債券"
    assert calls == [tracker.CATALOG, tracker.TPEX_CATALOG, tracker.TPEX_CATALOG]


def test_active_etf_sync_requires_both_official_catalogs():
    from main_function_loader import functions_tree

    scope = {}
    exec(compile(functions_tree({"_active_etf_sync_current"}), "main.py", "exec"), scope)
    current = scope["_active_etf_sync_current"]
    day = "2026-12-11"
    status = {"target_day": day, "quote_day": day}
    assert not current(status, day)
    status["catalog_checked"] = {"上市": day, "上櫃": "2026-12-10"}
    assert not current(status, day)
    status["catalog_checked"]["上櫃"] = day
    assert current(status, day)
    status["pending"] = ["00423A"]
    assert not current(status, day)


def test_public_holdings_requires_complete_dated_table():
    from etf_issuer_holdings import parse_public_holdings

    source = "https://popostock.cc/etf/00400A/"
    markup = """
    <h1>00400A 主動國泰動能高息</h1>
    <h2>完整持股（2026/12/11，共 2 檔）</h2>
    <table><tr><th>#</th><th>股票</th><th>代號</th><th>權重</th><th>股數</th></tr>
    <tr><td>1</td><td><a>甲公司</a></td><td>1234</td><td>40.5%</td><td>1,002,123</td></tr>
    <tr><td>2</td><td>乙公司</td><td>5678</td><td>50.2%</td><td>400,000</td></tr></table>
    """
    today = date(2026, 12, 11)
    snapshot = parse_public_holdings(markup, source, "00400A", today)
    assert snapshot["source"] == source and snapshot["day"] == today.isoformat()
    assert snapshot["unit"] == "shares" and snapshot["rows"]["1234"]["shares"] == 1002123
    for bad_markup in (markup.replace("共 2 檔", "共 3 檔"), markup.replace("2026/12/11", "2026/12/12"),
                       markup.replace("400,000", "—"), markup.replace("5678", "1234")):
        assert parse_public_holdings(bad_markup, source, "00400A", today) is None
    assert parse_public_holdings(markup, source, "00996A", today) is None


def test_mega_preserves_issuer_priority_and_uses_public_fallback(monkeypatch):
    import requests

    import etf_issuer_holdings as issuer

    day = date(2026, 12, 11)
    name = "主動兆豐台灣豐收"
    official = {"day": day.isoformat(), "source": issuer.MEGA}
    public = {"day": day.isoformat(), "source": issuer.PUBLIC_HOLDINGS + "00996A/"}
    monkeypatch.setitem(issuer.READERS, "兆豐", lambda *_: official)
    monkeypatch.setattr(issuer, "read_public_holdings", lambda *_: public)
    assert issuer.fetch_issuer("00996A", name, day) is official

    def unavailable(*_):
        raise requests.HTTPError("403")

    monkeypatch.setitem(issuer.READERS, "兆豐", unavailable)
    assert issuer.fetch_issuer("00996A", name, day) is public
    assert issuer.holdings_source_label(public["source"]) == "公開持股彙整"
    assert issuer.has_reader("主動國泰動能高息")


def test_late_official_nav_still_gets_the_units_mis_showed_that_day(monkeypatch):
    """兆豐 reports NAV to SITCA only after MIS has moved to the next day (00996A had no units)."""
    from datetime import datetime
    import active_etf_tracker as tracker

    day = "2026-12-17"
    listings = {"00996A": {"market": "上市"}}
    monkeypatch.setattr(tracker, "read_catalog", lambda today: dict(listings))
    monkeypatch.setattr(tracker, "read_tpex_catalog", lambda today: {})
    monkeypatch.setattr(tracker, "saved_market_quotes", lambda reader, market, basis:
                        {"00996A": {"day": day, "close": 9.3}} if market == "twse" else {})
    # 1st refresh (evening of the 17th): MIS shows the 17th's units; SITCA has nothing yet.
    mis = {"00996A": {"day": day, "time": "16:28:32", "units": 487399000.0, "units_source": tracker.NAV,
                      "units_change": 0.0, "nav": 9.12}}
    monkeypatch.setattr(tracker, "read_nav", lambda now: mis)
    monkeypatch.setattr(tracker, "read_sitca_nav", lambda today, products: {})
    saved = {}
    first = tracker.refresh_dashboard(datetime.fromisoformat(day), lambda key, max_age_seconds=None: saved.get(key),
                                      lambda key, value, **kw: saved.update({key: {"payload": value}}) or True, day)
    assert first["mis_units"]["00996A"][day]["units"] == 487399000.0
    assert "time" not in first["mis_units"]["00996A"][day]  # no churn on every refresh
    # 2nd refresh (next morning): MIS already moved on, SITCA now has the 17th.
    monkeypatch.setattr(tracker, "read_nav", lambda now: {"00996A": {"day": "2026-12-18", "time": "09:01:00",
                                                                     "units": 487400000.0, "units_source": tracker.NAV}})
    monkeypatch.setattr(tracker, "read_sitca_nav", lambda today, products: {
        ("00996A", day): {"day": day, "nav": 9.28, "source": tracker.SITCA_NAV}})
    second = tracker.refresh_dashboard(datetime.fromisoformat("2026-12-18T09:05:00"), lambda key, max_age_seconds=None: saved.get(key),
                                       lambda key, value, **kw: saved.update({key: {"payload": value}}) or True, day)
    point = {p["day"]: p for p in second["history"]["00996A"]}[day]
    assert point["nav"] == 9.28 and point["units"] == 487399000.0 and point["source"] == tracker.SITCA_NAV
    assert sorted(second["mis_units"]["00996A"]) == [day, "2026-12-18"]


def test_mis_units_keep_only_recent_days():
    import active_etf_tracker as tracker
    old = {"00996A": {f"2026-12-{d:02d}": {"units": d} for d in range(1, 10)}, "00000A": {"2026-12-01": {"units": 1}}}
    kept = tracker.remember_mis_units(old, {}, {"00996A": {}})
    assert list(kept) == ["00996A"] and len(kept["00996A"]) == tracker.MIS_UNITS_DAYS
    assert max(kept["00996A"]) == "2026-12-09"


def test_dashboard_reads_catalog_snapshot_with_long_max_age():
    import active_etf_tracker as tracker
    from datetime import datetime
    # 週末商品清單沒變 → 快照超過 24 小時；頁面不能因此顯示「找不到官方資料」。
    seen = []
    tracker.CACHE["data"] = {}
    payload = {"products": {"00981A": {"code": "00981A"}}}

    def read(key, max_age_seconds=None):
        seen.append(max_age_seconds)
        return {"payload": payload}

    data = tracker.dashboard(datetime.fromisoformat("2026-12-27T08:52:00"), read, lambda *a, **k: False)
    assert data == payload
    assert seen == [tracker.KEY_MAX_AGE] and tracker.KEY_MAX_AGE >= 7 * 86400
    tracker.CACHE["data"] = {}
