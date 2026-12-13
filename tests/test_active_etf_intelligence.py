from datetime import date, timedelta
from math import isclose

from active_etf_intelligence import (detect_anomalies, divergence, forecast_research,
                                     lifecycle, refresh_fund, replay_position, study_returns,
                                     walk_forward_baseline)
from active_etf_intelligence_ui import VIEWS, render_research


def market_day(n):
    return (date(2026, 12, 1) + timedelta(days=n)).isoformat()


def positions(quantity, weight=5):
    return {"2330": {"shares": quantity, "weight": weight}} if quantity else {}


def market(n, price=100, *, volume=True):
    return [0, 100, 1000 if volume else None, price * 1000 if volume else None, 10_000]


def replay(quantities, quotes=None, units=None, weights=None):
    observations = {market_day(n): positions(x, (weights or {}).get(n, 5))
                    for n, x in quantities.items()}
    previous = {day: market_day((date.fromisoformat(day) - date(2026, 12, 1)).days - 1)
                for day in observations}
    default_quotes = {day: market(n) for n, day in enumerate(observations)}
    return replay_position("2330", observations, previous, quotes if quotes is not None else default_quotes,
                           units if units is not None else {day: 1000 for day in observations})


def test_history_start_and_mixed_position_weighting():
    amounts = {0: 8000, 1: 8500, 2: 9000, 3: 4500}
    ledger = replay(amounts, {market_day(0): market(0), market_day(1): market(1, 110),
                             market_day(2): market(2, 90), market_day(3): market(3, 120)})
    first, added, added_again, decreased = ledger["timeline"]
    assert ledger["baseline"] == market_day(0) and first["unknown"] == 8000
    assert isclose(added["coverage"], 500 / 8500 * 100)
    assert added_again["average"] == 100
    assert decreased["unknown"] == 4000 and decreased["tracked"] == 500
    assert decreased["basis_value"] == 50_000
    assert decreased["realized"] == ledger["realized"] == 10_000
    assert decreased["unrealized"] == 0


def test_observed_exit_reentry_and_dated_close_fallback():
    ledger = replay({0: 0, 1: 1000, 2: 0, 3: 1000},
                    {market_day(n): market(n, volume=n != 3) for n in range(4)})
    start, exit_row, second = ledger["timeline"]
    assert start["event"] == "新增" and start["observed_open"] == market_day(1)
    assert exit_row["event"] == "完全退出" and exit_row["tracked"] == 0
    assert second["cycle"] == 2 and second["first_cost"] == market_day(3)
    assert second["price_source"] == "當日正式收盤" and second["average"] == 100


def test_subscriptions_fund_split_and_stock_rebasing():
    subscription = replay({0: 100, 1: 120}, units={market_day(0): 100, market_day(1): 120})["current"]
    assert subscription["raw"] == 20 and subscription["adjusted"] == 0
    assert subscription["flow_uncertain"] and subscription["tracked"] == 20
    fund_split = replay({0: 100, 1: 100}, units={market_day(0): 100, market_day(1): 200})["current"]
    assert fund_split["adjusted"] is None and fund_split["shares"] == 100 and fund_split["raw"] == 0
    split = replay({0: 100, 1: 200}, {market_day(0): market(0), market_day(1): [0, 50, 1000, 50_000, 20_000]})
    assert split["current"]["unknown"] == 200 and split["current"]["average"] is None
    reduction = replay({0: 100, 1: 50}, {market_day(0): market(0), market_day(1): [0, 200, 1000, 200_000, 5000]})
    assert reduction["current"]["raw"] is None and reduction["realized"] is None


def test_missing_disclosure_and_unpriced_quantities():
    ledger = replay({0: 100, 1: 200, 3: 250, 4: 300},
                    {market_day(n): market(n) for n in [0, 1, 3]})
    first, added, gap, unpriced = ledger["timeline"]
    assert added["tracked"] == 100
    assert gap["event"] == "揭露缺口" and gap["unknown"] == 250
    assert unpriced["unpriced"] == 50 and unpriced["coverage"] == 0
    assert unpriced["adjusted"] is None
    assert unpriced["unknown"] + unpriced["unpriced"] + unpriced["tracked"] == unpriced["shares"]


def test_revision_replay_is_idempotent_and_retains_earlier_basis():
    def snapshot(day, qty, at):
        return {"day": day, "source": "official", "unit": "shares", "obtained_at": at,
                "rows": positions(qty)}

    initial = snapshot(market_day(0), 100, "2026-12-01T18:00:00+08:00")
    older = snapshot(market_day(1), 200, "2026-12-02T18:00:00+08:00")
    revised = snapshot(market_day(1), 225, "2026-12-02T19:00:00+08:00")
    quotes = lambda *_: {"2330": {market_day(0): market(0), market_day(1): market(1)}}
    previous = lambda day: (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    def build(raw, saved, result):
        return refresh_fund("00981A", {"kind": "台股"}, raw, saved, "2026-12-02T20:00:00+08:00",
                            quotes, previous, [], result)
    archive, view = build({"history": [older, initial]}, {}, {})
    amended, updated = build({"history": [revised], "revisions": [older]}, archive, view)
    assert amended["disclosures"][market_day(1)][0]["snapshot"]["rows"]["2330"]["shares"] == 200
    assert updated["baseline"] == market_day(0) and updated["ledgers"]["2330"]["current"]["tracked"] == 125
    assert build({"history": [revised], "revisions": [older]}, amended, updated) == (amended, updated)


def test_lifecycle_confirmation_and_anomaly_no_lookahead():
    ledger = replay({0: 0, 1: 1000, 2: 1500, 3: 1600, 4: 0},
                    weights={1: 3, 2: 4, 3: 5})
    history = lifecycle(ledger["timeline"])
    assert [x["phase"] for x in history["transitions"]] == ["初始建倉", "加速配置", "完全退出"]
    values = {market_day(n): {"intensity": n, "changes": [], "comparable": 4, "observed": 4} for n in range(22)}
    report = detect_anomalies(values)
    assert report["events"][0]["day"] == market_day(20) and report["events"][0]["sample"] == 20
    assert detect_anomalies(dict(list(values.items())[:21]))["events"] == report["events"][:1]
    forecast = forecast_research(ledger, market_day(2))
    assert forecast["comparable_days"] == 2 and forecast["probabilities"] is None


def test_divergence_only_calls_opposed_adjusted_positions_adjusted():
    left = replay({0: 100, 1: 120}, units={market_day(0): 100, market_day(1): 120})
    right = replay({0: 100, 1: 80}, units={market_day(0): 100, market_day(1): 100})
    assert divergence({"A": left, "B": right})[0]["basis"] == "raw"
    left = replay({0: 100, 1: 120})
    assert divergence({"A": left, "B": right})[0]["basis"] == "adjusted"


def test_all_views_render_and_forecast_never_invents_probabilities():
    product = {"00981A": {"name": "測試 ETF"}}
    snapshot = {"ledgers": {"2330": replay({0: 100, 1: 150})}}
    for view, label in VIEWS.items():
        markup = render_research(view, "00981A", "2330", product, snapshot, {},
                                 names={"2330": "測試股票"}, target=market_day(2), window=20, back="/web/active-etf")
        assert f"<h2>{label}</h2>" in markup
        assert "研究資料累積中" in markup if view == "forecast" else "主動 ETF" in markup


def test_chart_gaps_and_directional_marks():
    from active_etf_charts import time_chart
    from active_etf_intelligence_ui import divergence_view, dna_view

    rows = [{"day": market_day(i), "move": move} for i, move in enumerate((12, None, -8, 0))]
    chart = time_chart(rows, (("move", "異動"),), "異動", "張", bars=True, signed=True)
    assert chart.count("<rect") == 3
    assert 'class="etfc-fill-up" data-etf-bar="up"' in chart
    assert 'class="etfc-fill-down" data-etf-bar="down"' in chart
    assert 'class="etfc-fill-neutral" data-etf-bar="flat"' in chart
    trace = time_chart(rows, (("move", "異動"),), "異動", "張").split('class="etfc-trace" d="')[1].split('"')[0]
    assert trace.count("M") == 2 and trace.count("L") == 1
    assert "目前沒有可繪製的資料" in time_chart(rows[1:2], (("move", "異動"),), "異動", "張")

    ledgers = {"A": replay({0: 100, 1: 120}), "B": replay({0: 100, 1: 80})}
    markup = divergence_view(ledgers, "2330", {})
    assert "etfc-tone-up etfc-divergence" in markup and "etfc-tone-down etfc-divergence" in markup
    assert dna_view({}, "A", 20).count("etfc-rank-track is-missing") == 6


def test_cost_view_explains_coverage_gap_and_period_end_quantity():
    from active_etf_intelligence_ui import cost_view

    ledger = replay({0: 7_804_000, 1: 8_022_000})
    output = cost_view(ledger, {}, "2330", 20)
    assert "218,000 股 · 2.7%" in output and "7,804,000 股 · 97.3%" in output
    assert "異動 +218,000 股" in output and "期末 8,022,000 股" in output
    assert "收盤價與可估部位的每股成本相同" in output


def test_backfill_prioritizes_gaps_and_only_uses_exact_disclosures(monkeypatch):
    from active_etf_intelligence import recover_disclosure_gaps

    code = "00980A"
    days = [market_day(i) for i in range(5, -1, -1)]
    products = {code: {"name": "主動野村臺灣優選", "kind": "台股", "listed": days[-2]}}
    histories = {code: {days[0]: {}, days[2]: {}}}
    requests = []

    def read(code, name, day):
        requests.append(day)
        return {"day": day if day == days[1] else days[0], "source": "issuer",
                "unit": "shares", "rows": positions(300), "obtained_at": "archive-read"}

    monkeypatch.setattr("etf_issuer_holdings.fetch_dated_holdings", read)
    recovered, checked = recover_disclosure_gaps(products, histories, days, {}, days[0], limit=2)
    assert requests == [days[1], days[3]]
    assert set(recovered[code]) == {days[1]}
    assert "obtained_at" not in recovered[code][days[1]]
    assert checked[code][days[3]] == days[0]
    recover_disclosure_gaps(products, histories, days, checked, days[0])
    assert requests == [days[1], days[3], days[4]]


def test_backfill_replay_keeps_saved_market_evidence_and_reprices_missing_additions():
    first, latest = market_day(0), market_day(1)
    official = market(0)
    snapshots = [{"day": day, "source": "issuer", "unit": "shares", "rows": positions(shares)}
                 for day, shares in ((first, 100), (latest, 120))]
    inputs, result = refresh_fund(
        "00980A", {"kind": "台股"}, {"history": snapshots[1:]}, {"quotes": {"2330": {first: official}}},
        "2026-12-12T09:00:00+08:00", lambda *_: {}, lambda _day: first, [], {},
        recovered={first: snapshots[0]},
        fallback_quotes={"2330": {first: [1, 200], latest: [0, 100, 1000, 100_000]}},
    )
    assert inputs["quotes"]["2330"][first] == official
    assert result["ledgers"]["2330"]["current"]["tracked"] == 20
    assert inputs["disclosures"][first][0]["observed_live"] is False


def test_event_study_uses_only_complete_sessions_after_verified_availability():
    days = [market_day(i) for i in range(10)]
    events = [{"day": days[0], "available": None}, {"day": days[1], "available": days[2] + "T18:00:00+08:00"}]
    quotes = {day: [2, 100] for day in days[3:8]}
    quotes[days[2]] = [80, 100]
    result = study_returns(events, days, quotes, {day: 1 for day in days})
    assert set(result) == {days[1]} and set(result[days[1]]) == {5}
    assert isclose(result[days[1]][5]["excess"], 100 * (1.02 ** 5 - 1.01 ** 5))
    del quotes[days[4]]
    assert not study_returns(events, days, quotes, {day: 1 for day in days})


def test_walk_forward_excludes_a_label_not_known_at_the_cutoff():
    dataset = [{"as_of": market_day(i) + "T18:00:00+08:00", "target": market_day(i + 1),
                "actual_available": market_day(i + 1) + "T19:00:00+08:00", "actual_class": i % 3}
               for i in range(61)]
    assert walk_forward_baseline(dataset)["evaluated"] == 0
    dataset.append({"as_of": market_day(62) + "T18:00:00+08:00", "target": market_day(63),
                    "actual_available": market_day(63) + "T18:00:00+08:00", "actual_class": 0})
    assert walk_forward_baseline(dataset)["evaluated"] == 1


def test_research_background_batch_archives_and_publishes_only_complete_writes():
    from datetime import datetime, timezone
    from main_function_loader import functions_tree
    from industry_map_store import IndustryStore

    first, latest = market_day(0), market_day(1)
    now = datetime(2026, 12, 2, 9, tzinfo=timezone.utc)
    code = "00981A"
    raw_key = "active_etf_holdings:" + code
    raw = {raw_key: {"payload": {"history": [
        {"day": first, "rows": positions(100), "unit": "shares", "source": "issuer"},
        {"day": latest, "rows": positions(130), "unit": "shares", "source": "issuer"},
    ]}}}
    written = {}
    fail_fund_once = True

    def save(key, payload, **kwargs):
        nonlocal fail_fund_once
        if ":fund:" in key and fail_fund_once:
            fail_fund_once = False
            return False
        written[key] = {"computed_at": now, "payload": payload, "source_meta": kwargs.get("source_meta")}
        return True

    scope = dict(timezone=timezone, _load_shared_data_snapshot=lambda key, **_: written.get(key),
                 _load_shared_data_snapshots_bulk=lambda keys, **_: raw, _save_shared_data_snapshot=save,
                 _active_etf_previous_day=lambda day: (date.fromisoformat(day) - timedelta(days=1)).isoformat(),
                 _etf_lookup_market=lambda dates, *args, **kwargs: {"2330": {day: market(0) for day in dates}})
    exec(compile(functions_tree({"_refresh_etf_intelligence"}), "main.py", "exec"), scope)
    launch = scope["_refresh_etf_intelligence"]
    data = {"products": {code: {"name": "測試 ETF", "kind": "台股"}}}
    assert "未保存" in launch(data, latest, now)
    assert all(not key.endswith(":index") for key in written)
    assert "1/1" in launch(data, latest, now)
    assert len(written) == 3
    index = IndustryStore.unpack(written["active_etf_intelligence:v1:index"]["payload"])
    assert index["funds"][code]["baseline"] == first and index["funds"][code]["priced"] == 1
    assert index["positions"]["2330"][code]["current"]["tracked"] == 30
    assert "已更新" in launch(data, latest, now)


def test_anomaly_notice_is_opt_in_and_deduplicates_revisions():
    from unittest.mock import Mock
    from notification_center import notification_id, notification_scope, read_events

    day = date(2026, 12, 11)
    first = {"title": "異常", "detail": "第 90 百分位", "event_key": "00981A"}
    revised = {**first, "detail": "第 95 百分位"}
    assert notification_id(str(day), "etf_anomaly", first) == notification_id(str(day), "etf_anomaly", revised)
    cur = Mock()
    cur.fetchall.return_value = [(day, "00981A", first)]
    assert read_events(cur, "etf_anomaly", "user-1", day) == [(str(day), first)]
    sql, params = cur.execute.call_args.args
    assert "preference.payload->>'enabled' = 'true'" in sql
    assert params[0].endswith(notification_scope("user-1") + ":")
    assert len(params[1]) == 14


def test_etf_notifications_group_without_duplicate_ids_and_link_to_the_report_date():
    from notification_center import notification_id, render_center

    day = "2026-12-10"
    report = {"title": "1 檔主動 ETF 操作日報已更新", "event_key": "daily",
              "fund_count": 1, "comparable": 2, "disclosed": 3, "total": 4,
              "funds": [{"code": "00981A", "name": "主動統一台股增長", "changes": 5}]}
    stock = {"title": "台積電持股異動", "event_key": "2330", "up": 3, "down": 1}
    anomaly = {"title": "主動統一台股增長｜顯著異常", "event_key": "00981A"}
    feeds = {"etf_reports": [(day, report)], "etf_lookup": [(day, stock)], "etf_anomaly": [(day, anomaly)]}
    result = render_center("etf_lookup", feeds, allowed=feeds.keys())
    all_ids = result.split('data-notice-ids="', 1)[1].split('"', 1)[0].split()
    assert len(set(all_ids)) == len(all_ids) == 3
    assert 'data-notice-tab="active_etf" data-haptic="none" aria-current="page"' in result
    assert 'data-notice-tab="etf_lookup"' not in result
    assert "view=reports&amp;date=2026-12-10" in result
    assert "code=00981A&amp;tab=daily&amp;date=2026-12-10" in result
    assert 'data-direction="up">增持 <b>3 檔</b>' in result
    assert 'data-direction="down">減持 <b>1 檔</b>' in result
    assert notification_id(day, "etf_reports", report) == notification_id(
        day, "etf_reports", {**report, "title": "2 檔主動 ETF 操作日報已更新"})


def test_report_notice_only_counts_real_comparable_changes_and_handles_retries():
    from main_function_loader import functions_tree

    saved = {}
    writes = []

    def store(key, payload, **kwargs):
        saved[key] = {"payload": payload}
        writes.append(payload)
        return True

    scope = {"_load_shared_data_snapshot": saved.get, "_save_shared_data_snapshot": store}
    exec(compile(functions_tree({"_save_etf_report_notice"}), "main.py", "exec"), scope)
    scope = scope["_save_etf_report_notice"]
    products = {"A": {"name": "A 基金"}, "B": {"name": "B 基金"}, "C": {"name": "C 基金"}}
    audit = {"A": {"current": {"day": market_day(1)}, "changes": 3},
             "B": {"current": {"day": market_day(1)}, "changes": 0}, "C": {"changes": None}}
    assert "已保存" in scope(products, market_day(1), audit)
    assert "已同步" in scope(products, market_day(1), audit)
    assert len(writes) == 1
    assert writes[0]["comparable"] == 2 and writes[0]["disclosed"] == 2 and writes[0]["fund_count"] == 1
    assert writes[0]["funds"] == [{"code": "A", "name": "A 基金", "changes": 3}]


def test_detail_shows_same_disclosure_cost_and_links_to_holding_history():
    from active_etf_tracker import render_detail, render_holding_history

    code, day = "00981A", market_day(1)
    product = {"kind": "台股", "name": "測試 ETF"}
    stock = {"code": "2330", "name": "測試股票", "shares": 8500, "weight": 8}
    holdings = [{"day": day, "rows": {"2330": stock}, "source": "https://example.test", "unit": "shares"}]
    ledger = {"day": day, "shares": 8500, "average": 100.12, "coverage": 500 / 8500 * 100}
    research = {"basis": day, "ledgers": {"2330": {"current": ledger}}}
    props = (code, {"products": {code: product}}, holdings, {}, date.fromisoformat(day))
    page = render_detail(*props, initial_tab="holdings", research=research)
    daily = render_detail(*props, initial_tab="daily", holdings_day=day, previous_day=market_day(0))
    assert '<details class="etf-disclosure"><summary>' in daily
    assert '<details class="etf-disclosure" open>' not in daily
    assert "主要持股" not in page and page.count("經理人情報") == 1
    assert all(f"research={tab}" in page for tab in ("dna", "anomaly", "forecast"))
    assert "<strong>100.12</strong>" in page and "覆蓋 5.9%" in page and "元／股" in page
    assert 'class="etf-holding-row-link"' in page and "holding=2330" in page
    assert "紀錄 ›" not in page and "research=cost" not in page
    history = render_holding_history(code, "2330", holdings, {}, {}, show_cost=True)
    assert "research=cost&amp;fund=00981A&amp;symbol=2330&amp;back=holding" in history
    assert "成本未知" in render_detail(*props, research={"basis": day, "ledgers": {
        "2330": {"current": {**ledger, "average": None, "coverage": 0}}}})
    assert "<strong>100.12</strong>" not in render_detail(*props, research={"basis": market_day(0), "ledgers": research["ledgers"]})
    unknown = render_detail(*props, research={"basis": day, "ledgers": {"2330": {"current": {**ledger, "shares": 9000}}}})
    assert "<strong>100.12</strong>" not in unknown and "待同步" in unknown


def test_bootstrap_uses_latest_persisted_holdings_once_without_trading_day_guard():
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import Mock

    from active_etf_intelligence import HISTORY_BACKFILL_VERSION, PREFIX
    from active_etf_tracker import KEY
    from main_function_loader import functions_tree

    friday = "2026-12-11"
    weekend = datetime(2026, 12, 12, 2, tzinfo=timezone.utc)
    snapshots = {KEY: {"payload": {"products": {"00981A": {}}}},
                 "sync-status": {"payload": {"target_day": friday, "with_holdings": 50}}}
    work = Mock()
    now = 1000
    scope = dict(time=SimpleNamespace(monotonic=lambda: now), _etf_research_bootstrap_checked_at=-3600,
                 _load_shared_data_snapshot=lambda key, **kwargs: snapshots.get(key),
                 ACTIVE_ETF_SYNC_STATUS="sync-status", _background_work_memory_safe=lambda **kwargs: True,
                 run_in_background=work, _refresh_etf_intelligence=Mock())
    exec(compile(functions_tree({"_queue_etf_research_bootstrap"}), "main.py", "exec"), scope)
    scope["_queue_etf_research_bootstrap"](weekend)
    work.assert_called_once()
    work.call_args.args[1]()
    scope["_refresh_etf_intelligence"].assert_called_once_with(snapshots[KEY]["payload"], friday, weekend)
    scope["_queue_etf_research_bootstrap"](weekend)
    now += 700
    snapshots[PREFIX + "index"] = {"source_meta": {"history_backfill_version": HISTORY_BACKFILL_VERSION}}
    scope["_queue_etf_research_bootstrap"](weekend)
    work.assert_called_once()
def test_dividend_chart_uses_each_days_close_and_shows_next_payment():
    from datetime import date

    from active_etf_tracker import render_dividend

    records = [
        {"ex_date": "2025-12-12", "amount": 1, "payment_date": None},
        {"ex_date": "2026-12-10", "amount": .4444, "payment_date": "2026-12-29"},
        {"ex_date": "2026-12-30", "amount": 10, "payment_date": None},
    ]
    points = [{"day": "2026-12-09", "close": 10}, {"day": "2026-12-10", "close": 20}]
    rendered = render_dividend(records, points, {"day": "2026-12-11", "close": 20},
                               "2026-12-11", date(2026, 12, 13))
    assert "近 12 個月各次配息" in rendered and "配息率走勢" in rendered
    assert "2026-12-09 · 近 12 個月配息率 10.00 %" in rendered
    assert "2026-12-11 · 近 12 個月配息率 7.22 %" in rendered
    assert "2026-12-10 · 每單位配息 0.4444 元／單位" in rendered
    assert "2026-12-30" not in rendered and "公告發放日" in rendered
