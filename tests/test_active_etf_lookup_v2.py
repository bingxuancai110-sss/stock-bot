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
    assert all(label in output for label in ("籌碼總覽", "持有分布", "異動追蹤", "經理人動向", "較早揭露仍持有", "尚未取得揭露"))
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
