from base64 import b64encode
import json
import zlib
from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path

import pytest

from shadow_fund import FUNDS, POLICY, account_fund, advance_episodes, allocation, point_change, rank_leaders, signals_by_stock
from shadow_fund_inputs import normalize_session, verified_quote
from shadow_fund_store import clock_slot, process_batch, read_funds, read_leaders
from shadow_fund_ui import render_lab
from main_function_loader import source as main_source

TZ = timezone(timedelta(hours=8))


def _market():
    return {"close": 100, "turnover20": 500_000_000, "volume20": 5_000_000, "coverage": 1,
            "industry": "電子", "volatility": .015, "action_verified": True, "tradable": True,
            "relative": .99, "return5": -.06, "relative5": .06}


def _signal(score=95, keep=True):
    return {"entry": True, "score": score, "keep": keep, "reason": "可驗證的測試訊號"}


def test_units_share_actions_and_nav_must_match():
    assert point_change(1000, 1500, 1000, 1500, 10, 5, stock_ratio=1) == (500, 0, 0)
    assert point_change(1000, 2000, 1000, 2000, 10, 5, stock_ratio=2, fund_ratio=2) == (1000, 0, 0)
    assert point_change(1000, 500, 1000, 1000, 10, 5, stock_ratio=.5)[2] == 0
    assert point_change(1000, 2000, 1000, 2000, 10, 5, stock_ratio=1) is None
    assert point_change(1000, 2000, 1000, 1000, None, 5, stock_ratio=1) is None
    assert point_change(1000, 0, 1000, 1000, 10, 5, stock_ratio=None) is None


def test_published_evidence_and_late_arrivals_are_distinguished():
    day, previous = "2026-12-11", "2026-12-10"
    clock = datetime(2026,12,11,19,0,tzinfo=TZ)
    meta = {"listed": "2026-10-01"}
    old = {"rows": {"2330":{"shares":100}}, "source":"issuer"}
    visible = {"rows": {"2330":{"shares":110}}, "source":"issuer"}
    late = {"rows": {"2330":{"shares":190}}, "source":"issuer"}
    history = {"ETF": {day: [(clock.isoformat(),visible),((clock+timedelta(minutes=35)).isoformat(),late)],
                       previous: [((clock-timedelta(days=1)).isoformat(),old)]}}
    nav = {"ETF": {session: {"units":1000,"nav":10} for session in (previous,day)}}
    rows, coverage, ready, _ = normalize_session(
        day,previous,history,{"ETF":meta},nav,{"2330":dict(_market(),ratio=1)},clock,[previous,day])
    assert len(rows) == 1 and rows[0]["raw"] == 10 and not rows[0]["new_layout"]
    assert coverage["comparable"] == 1 and not ready
    assert normalize_session(day,previous,{},{"ETF":meta},nav,{},clock,[previous,day])[0] == []


def test_early_exchange_units_are_paired_with_official_nav_and_previous_delta(monkeypatch):
    from active_etf_tracker import NAV, SITCA_NAV, read_nav

    day, previous = "2026-12-16", "2026-12-15"
    clock = datetime(2026, 12, 16, 19, 0, tzinfo=TZ)
    sample = {"a": "00406A", "c": "1100", "d": "100", "f": "999", "i": "20261216", "j": "13:34:45"}
    response = type("Response", (), {"json": lambda self: {"a1": [{"msgArray": [sample]}]}})()
    monkeypatch.setattr("active_etf_tracker.fetch", lambda url: response)
    point = read_nav(clock)["00406A"]
    assert point["units"] == 1100 and point["units_source"] == NAV and "nav" not in point
    observed = {session: [(clock.isoformat(), {"rows": {"2330": {"shares": shares}}, "source": "issuer"})]
                for session, shares in ((previous, 1000), (day, 1100))}
    args = (day, previous, {"00406A": observed}, {"00406A": {"listed": previous}})
    official = dict(point, source=SITCA_NAV, nav=10)
    markets = {"2330": dict(_market(), ratio=1)}
    for current, comparable in ((official, 1), (dict(official, units_change=None), 0),
                                (dict(official, source=NAV), 0), (dict(official, day=previous), 0)):
        rows, coverage, _, _ = normalize_session(*args, {"00406A": {day: current}},
                                                 markets, clock, [previous, day])
        assert coverage["comparable"] == comparable
        if comparable:
            assert rows[0]["raw"] == 100 and rows[0]["adjusted"] == pytest.approx(0)


def test_tpex_falls_back_to_dated_csv_and_rejects_an_incomplete_file():
    import requests
    from shadow_fund_actions import REPORTS, fetch_report_rows, tpex_csv_rows

    session = date(2026, 12, 16)
    url, market = REPORTS["tpex_ex"]
    content = ('櫃買除權息資訊\n資料日期:115/12/16至115/12/16\n除權息日期,代號,名稱\n'
               '115/12/16,6488,環球晶\n共1筆\n').encode("cp950")
    seen = []
    def get(_url, params, **kwargs):
        seen.append(params["response"])
        if params["response"] == "json":
            raise requests.Timeout()
        return type("Response", (), {"raise_for_status": lambda self: None, "content": content})()
    rows = fetch_report_rows(session, "tpex_ex", url, market, get, (1, 1))
    assert seen == ["json", "csv"] and rows[0]["代號"] == "6488"
    with pytest.raises(ValueError):
        tpex_csv_rows(content, session - timedelta(days=1), "tpex_ex")
    with pytest.raises(ValueError):
        tpex_csv_rows(content.replace("共1筆".encode("cp950"), "共2筆".encode("cp950")),
                      session, "tpex_ex")


def test_expensive_stock_is_bought_in_odd_lots():
    market = {"3661": dict(_market(), close=4125)}
    signal = {"3661": {"SF05": dict(score=90, entry=True, keep=True, factors={}, reason="")}}
    result = account_fund("SF05", {"cash": 10_000_000, "positions": {}}, market, signal, "2026-12-31",
                          rebalance=True, ready=True)
    bought = result[4][0]
    assert bought["qty"] % 1000 and bought["symbol"] == "3661"
    assert bought["gross"] <= 10_000_000 * result[3]["3661"]["target"]


def test_mature_leaders_ties_and_cooldown():
    def new(etf):
        return dict(etf=etf, symbol="2330", bps=23, new_layout=True, industry="電子")
    episode = advance_episodes("2026-12-11",1,[new("A"),new("B")],{}, {})[0]
    updated = advance_episodes("2026-12-15",3,[new("C")],{"2330":episode},{})[0]
    assert [row["lag"] for row in updated["members"]] == [0,0,2]
    assert rank_leaders([updated],9) == {}
    ranked = rank_leaders([updated],10)
    assert ranked["B"]["first_share"] == 50 and ranked["B"]["lead_days"] == 2
    assert ranked["B"]["score"] is None
    assert advance_episodes("2026-12-20",12,[new("C")],{"2330":updated},{})[0]["session"] == 1


def test_five_strategy_eligibility_and_revenue():
    symbols = {"2330","2454"}
    def day(count):
        return {"events":[dict(symbol="2330",etf=str(index),bps=20) for index in range(count)],
                "observed": 4,"expected":4,"invalid":{}}
    daily = [day(0)]*15+[day(4)]*5
    episode = {"2330":{"session":15,"qualified":{"1":95},"reductions":[],
                       "members":[{"lag":0,"bps":40},{"lag":2,"bps":20}]}}
    market = {"2330":_market(), "2454":dict(_market(),return5=.09,relative5=-.09)}
    result = signals_by_stock(daily,symbols,market,episode,{"2330":95},17,4)["2330"]
    assert all(result[fund]["entry"] for fund in FUNDS)
    assert result["SF05"]["factors"]["REV"] == 28.5
    met = [result[fund]["score"] for fund in list(FUNDS)[:4]]
    assert result["SF05"]["score"] == pytest.approx(.70 * sum(met) / 4 + 28.5)
    # 還沒有領先 ETF 的紀錄時，照其他符合的方法算，不會整檔不能買。
    early = signals_by_stock(daily,symbols,market,{},{"2330":95},17,4)["2330"]
    met = [early[fund]["score"] for fund in ("SF01","SF03","SF04")]
    assert early["SF05"]["entry"] and "SF02" not in early["SF05"]["factors"]
    assert early["SF05"]["score"] == pytest.approx(.70 * sum(met) / 3 + 28.5)
    missing = signals_by_stock(daily,symbols,market,episode,{},17,4)["2330"]["SF05"]
    assert missing["score"] is None
    expired = signals_by_stock(daily,symbols,market,episode,{"2330":95},35,4)["2330"]["SF02"]
    assert not expired["entry"] and not expired["keep"]


@pytest.mark.parametrize("fund", FUNDS)
def test_fund_allocates_all_candidates_and_preserves_independent_cash(fund):
    market = {str(i): dict(_market(),industry=str(i%10)) for i in range(35)}
    signal = {code: {fund:_signal()} for code in market}
    low_cash = allocation(fund,signal,market,{},dict(POLICY,cash_factor=.5))
    high_cash = allocation(fund,signal,market,{},dict(POLICY,cash_factor=3))
    assert len([row for row in low_cash.values() if row["target"] > 0]) == 35
    assert 0 < sum(row["target"] for row in high_cash.values()) < sum(row["target"] for row in low_cash.values()) < 1
    initial = {"cash":10_000_000,"positions":{}}
    book, summary, positions, _, fills, _ = account_fund(
        fund,initial,market,signal,"2026-12-11",rebalance=True,ready=True)
    assert positions and initial["cash"] == 10_000_000
    assert book["cash"] >= 0 and all(fill["price"] == 100 for fill in fills)
    assert round(book["cash"] + sum(row["value"] for row in positions.values()), 2) == summary["assets"]
    assert round(10_000_000-summary["assets"],2) == round(sum(row["fees"]+row["slippage"] for row in fills),2)


def test_unknown_and_untradeable_preserve_positions_no_fake_exit():
    state = {"cash":9_900_000,"positions":{"2330":{"qty":1000,"cost":100000,"close":100,"industry":"電子"}}}
    result = account_fund("SF01",state,{"2330":dict(_market(),tradable=False)},{"2330":{"SF01":_signal(35,False)}},
                          "2026-12-11",rebalance=False,ready=True)
    assert result[2]["2330"]["qty"] == 1000 and not result[4]
    outcome = account_fund("SF01",state,{},{},"2026-12-11",rebalance=False,ready=False)
    assert outcome[1]["daily"] is None and "2330" in outcome[2] and not outcome[4]


def test_cash_dividend_and_split_reconcile():
    price = verified_quote([0,100,500,50000,1000],[-2,49,500,24500,2000],
                           {"source":"verified","ratio":2,"cash":2,"pay_day":"2026-12-15"})
    state = {"cash":9_900_000,"positions":{"2330":{"qty":1000,"cost":100000,"close":100,"industry":"電子"}}}
    result = account_fund("SF01",state,{"2330":dict(_market(),**price)},{},"2026-12-11",rebalance=False,ready=False)
    assert price["relative"] == 1 and result[2]["2330"]["qty"] == 2000
    assert result[1]["assets"] == 10_000_000
    assert result[0]["receivables"][0]["amount"] == 2000
    today = dict(_market(),close=49)
    payable = dict(result[0],positions=result[2])
    next_result = account_fund("SF01",payable,{"2330":today},{},"2026-12-15",rebalance=False,ready=False)
    assert next_result[1]["assets"] == 10_000_000 and not next_result[0]["receivables"]


def test_recovery_clock_and_initial_browser_empty_state():
    def clock(h,m):
        return clock_slot(datetime(2026,12,11,h,m,tzinfo=TZ))
    assert [clock(18,50),clock(19,0),clock(19,15),clock(19,30),clock(19,31)] == [
        "preflight","primary","retry","final",None]
    html = render_lab({})
    assert all(fund in html for fund in FUNDS) and "未成立" in html and "19:00" in html


def test_waiting_batch_explains_gates_without_a_full_width_hero_graphic():
    batch = dict(day="2026-12-16", status="waiting", time="19:15",
                 coverage={"slot": "retry", "expected": 27, "comparable": 15,
                           "rejected": {"00406A": "基金單位數待核對"},
                           "corporate_actions": {"listed": True, "otc": False}})
    html = render_lab({"batch": batch})
    # 一般使用者只看到一句白話；覆蓋率、門檻與排程時間這些後台細節不顯示。
    assert "資料確認中" in html and "確認完成後會自動更新" in html
    assert "門檻 21 檔" not in html and "基金單位數待核對" not in html and "下一次排程" not in html
    head = html.split('class="sfx-top"', 1)[1].split("</header>", 1)[0]
    assert "<svg" not in head


def test_incomplete_batch_explains_absent_daily_report():
    batch = dict(day="2026-12-14", status="incomplete", time="19:30",
                 coverage={"expected": 27, "comparable": 0, "rejected": {"00419A": "基金單位數待核對"}})
    for fund, tab in ((None, "overview"), ("SF01", "report")):
        html = render_lab({"batch": batch}, fund, tab)
        assert "12/14 沒有模擬成交" in html
        assert "0 <small>/ 27</small>" not in html and "基金單位數待核對" not in html


def test_expired_batch_shows_last_check_and_missing_sources():
    batch = dict(day="2026-12-15", status="expired", time="19:15",
                 coverage={"expected": 27, "comparable": 15,
                           "corporate_actions": {"listed": True, "otc": False}})
    html = render_lab({"batch": batch})
    assert "12/15 還沒有結果" in html
    assert "15 <small>/ 27</small>" not in html and "1 <small>/ 2</small>" not in html


@pytest.fixture
def postgres():
    dsn = os.getenv("SHADOW_TEST_DSN")
    if not dsn:
        pytest.skip("SHADOW_TEST_DSN is required for isolated PostgreSQL tests")
    import psycopg2
    conn = psycopg2.connect(dsn)
    # Unique schema so the test cannot alter other data on the database.
    from uuid import uuid4
    from psycopg2 import sql
    scope = sql.Identifier("test_shadow_" + uuid4().hex)
    with conn:
        with conn.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE SCHEMA {}").format(scope))
            cursor.execute(sql.SQL("SET search_path TO {},public").format(scope))
            cursor.execute("CREATE TABLE shared_data_snapshots(snapshot_key text primary key,data_date date,computed_at timestamptz,payload jsonb)")
    migrations = Path(__file__).parents[1] / "migrations"
    with conn.cursor() as cursor:
        cursor.execute((migrations / "001_shadow_fund.sql").read_text(encoding="utf-8"))
    try:
        yield conn
    finally:
        conn.rollback()
        with conn.cursor() as cursor:
            cursor.execute((migrations / "001_shadow_fund_down.sql").read_text(encoding="utf-8"))
            cursor.execute("SELECT to_regclass('shadow_batch')")
            assert cursor.fetchone()[0] is None
            cursor.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(scope))
        conn.commit()
        conn.close()


def _stage_source(conn, days, *, fill=False):
    from psycopg2.extras import Json
    from industry_map_store import IndustryStore
    more = ["00101A","00102A","00103A","00104A"]
    last = days[-1]
    now = datetime.fromisoformat(last).replace(hour=18, minute=50,tzinfo=TZ)
    products = {etf:{"kind":"台股","listed":days[0]} for etf in more}
    values = [{"day":day,"units":1_000_000,"nav":10} for day in days]
    with conn:
        with conn.cursor() as cursor:
            def save(key, day, payload, found):
                cursor.execute("""INSERT INTO shared_data_snapshots VALUES (%s,%s,%s,%s)
                                  ON CONFLICT(snapshot_key) DO UPDATE SET payload=EXCLUDED.payload, computed_at=EXCLUDED.computed_at""",
                               (key,day,found,Json(payload)))
            save("active_etf_dashboard_v1",last,{"products":products,"history":{etf:values for etf in more}},now)
            save("active_etf_holdings_sync_status",last,{"target_day":last,"current":4,"quote_day":last},now)
            from shadow_fund_actions import REPORTS, SOURCE_PREFIX
            save(SOURCE_PREFIX+last,last,{"coverage":dict.fromkeys(REPORTS,True)},now)
            for etf in more:
                history = []
                for index, day in enumerate(days):
                    if day==last and not fill:
                        continue
                    rows = {"2330":{"shares":10000+(max(0,index-46)*30000)},
                            "2454":{"shares":20000}, "3008":{"shares":20000}}
                    history.append({"day":day,"rows":rows,"unit":"shares","source":"issuer",
                                    "obtained_at":datetime.fromisoformat(day).replace(hour=18,tzinfo=TZ).isoformat()})
                save("active_etf_holdings:"+etf,last,{"history":history},now)
            for index, day in enumerate(days):
                prices = {"2330":[0,100,10000000,1000000000,1000000],
                          "2454":[0,100,10000000,1000000000,1000000],
                          "3008":[0,100,10000000,1000000000,1000000],
                          "0050":[0,50,10000000,500000000,1000000]}
                save(f"industry-map:close:v1:twse:{day}",day,{"packed":b64encode(zlib.compress(json.dumps({"day":day,"quotes":prices}).encode())).decode()},
                     datetime.fromisoformat(day).replace(hour=16,tzinfo=TZ))
            save("strength_list:state",last,{"rev":{"month":"202611","p":{"2330":.99,"9999":.5}}},now)


def test_postgres_recovery_atomic_fills_reports_and_rollback(postgres):
    def open_day(day):
        return day.weekday() < 5
    def previous(day):
        prior = date.fromisoformat(day)-timedelta(days=1)
        while not open_day(prior):
            prior -= timedelta(days=1)
        return prior.isoformat()
    days = ["2026-12-11"]
    for _ in range(50):
        days.insert(0,previous(days[0]))
    _stage_source(postgres,days,fill=False)
    when = datetime(2026,12,11,19,0,tzinfo=TZ)
    def run(at):
        return process_batch(postgres,at,previous=previous,is_open=open_day,
                             industry={"2330":"電子","2454":"電子","3008":"電子"},
                             leader_on=True,funds_on=True)
    assert run(when) == "waiting"
    _stage_source(postgres,days,fill=True)
    assert run(when.replace(minute=15)) == "completed"
    assert run(when.replace(minute=30)) == "completed"
    assert run(when+timedelta(days=1)) == "outside_session"
    with postgres.cursor() as cursor:
        model = read_funds(cursor)
        assert set(model["latest"]) == set(FUNDS) and len(model["series"]) == 5
        assert model["latest"]["SF01"]["fills"] > 0
        assert model["latest"]["SF02"]["fills"] == 0
        report = read_funds(cursor,fund="SF01",tab="report")
        assert len(report["fills"]) == report["report"]["fills"]
        assert all(row["effective_at"] == when.replace(minute=15).isoformat() and row["price_day"]==days[-1]
                   for row in report["fills"])
        events = read_leaders(cursor,symbol="2330")["observations"]
        assert events and events[0]["raw"] != 0
        assert "買賣了什麼" in render_lab(report,"SF01","report")
        today = read_funds(cursor)["today"]
        assert today and {row["fund"] for row in today} <= set(FUNDS) and all(row["actual"] is not None for row in today)
def test_postgres_five_sessions_and_publish_rollback(postgres, monkeypatch):
    import shadow_fund_store as store

    def session(day):
        return day.weekday() < 5

    def previous(day):
        prior = date.fromisoformat(day)-timedelta(days=1)
        while not session(prior):
            prior -= timedelta(days=1)
        return prior.isoformat()

    def calendar(day):
        dates = [day.isoformat()]
        for _ in range(50):
            dates.insert(0,previous(dates[0]))
        return dates

    start = date(2026,12,7)
    for offset in range(5):
        day = start+timedelta(days=offset)
        dates = calendar(day)
        _stage_source(postgres,dates,fill=True)
        when = datetime.combine(day,datetime.min.time(),TZ).replace(hour=19)
        options = dict(previous=previous,is_open=session,industry={},leader_on=True,funds_on=True)
        if not offset:
            original_book = store.store_book
            def broken(*args):
                original_book(*args)
                if args[2] == "SF02":
                    raise RuntimeError("rollback fixture")
            with monkeypatch.context() as patch:
                patch.setattr(store,"store_book",broken)
                with pytest.raises(RuntimeError,match="rollback fixture"):
                    store.process_batch(postgres,when,**options)
            with postgres.cursor() as cursor:
                cursor.execute("SELECT (SELECT count(*) FROM shadow_fund_day), (SELECT count(*) FROM shadow_fill)")
                assert cursor.fetchone() == (0,0)
            postgres.rollback()
        assert store.process_batch(postgres,when,**options) == "completed"
    with postgres.cursor() as cursor:
        cursor.execute("SELECT fund,count(*) FROM shadow_fund_day GROUP BY fund")
        assert dict(cursor.fetchall()) == dict.fromkeys(FUNDS,5)
        from scripts.check_shadow_staging import evaluate
        staged = evaluate(cursor)
        assert len(staged)==5 and all(row["pass_session"] for row in staged)
        cursor.execute("""SELECT sum(pg_total_relation_size(oid)) FROM pg_class
                          WHERE relnamespace=current_schema()::regnamespace AND relkind='r' AND relname LIKE 'shadow_%'""")
        added = cursor.fetchone()[0]
        print(f"five-session isolated PostgreSQL tables including indexes: {added} bytes")


def test_postgres_late_nav_day_is_recomputed_next_session(postgres):
    def session(day):
        return day.weekday() < 5

    def previous(day):
        prior = date.fromisoformat(day)-timedelta(days=1)
        while not session(prior):
            prior -= timedelta(days=1)
        return prior.isoformat()

    def run(day, *, late=False):
        dates = [day]
        for _ in range(50):
            dates.insert(0,previous(dates[0]))
        _stage_source(postgres,dates,fill=True)
        if late:  # 當天淨值還沒公布
            with postgres, postgres.cursor() as cursor:
                cursor.execute("""UPDATE shared_data_snapshots SET payload=jsonb_set(payload,'{history}',
                    (SELECT jsonb_object_agg(etf, items #- '{-1}') FROM jsonb_each(payload->'history') AS h(etf,items)))
                    WHERE snapshot_key='active_etf_dashboard_v1'""")
        when = datetime.fromisoformat(day).replace(hour=19,minute=30,tzinfo=TZ)
        return process_batch(postgres,when,previous=previous,is_open=session,industry={},
                             leader_on=True,funds_on=True)

    def signal_days():
        with postgres, postgres.cursor() as cursor:
            cursor.execute("SELECT day::text, ready, session_no FROM shadow_signal_day ORDER BY day DESC LIMIT 3")
            return cursor.fetchall()

    assert run("2026-12-08") == "completed"
    assert run("2026-12-09",late=True) == "incomplete"
    broken = signal_days()[0]
    assert broken[:2] == ("2026-12-09",False)
    with postgres, postgres.cursor() as cursor:
        model = read_funds(cursor)
        assert model["ready_streak"] == 0 and model["ready_pending"]["day"] == "2026-12-09"
    assert run("2026-12-10") == "completed"
    newest, healed, _ = signal_days()
    assert newest[:2] == ("2026-12-10",True)
    assert healed == ("2026-12-09",True,broken[2])
    with postgres, postgres.cursor() as cursor:
        assert read_funds(cursor)["ready_streak"] >= 3


def test_public_action_evidence_cross_checks_dates_and_ratios():
    from shadow_fund_actions import ex_action, mops_schedule, official_rows, reduction, split_action, twse_split_ratios

    day=date(2026,12,10)
    values=["2330","公司","期別","115/12/16","","","","7.00000137","","",
            "115/12/10","116/01/07","","","","","115/11/25","17:13:12","新台幣10.0000元"]
    html="<table>公司代號 除息交易日 現金股利發放日<tr>"+"".join(f"<td>{part}</td>" for part in values)+"</tr></table>"
    assert mops_schedule(html,day) == {"2330":(7.00000137,"2027-01-07")}
    assert mops_schedule(html,date(2026,12,11)) == {}
    assert ex_action({"權/息":"權息","權值+息值":"7.00"},"twse_ex")["unverified"]
    assert ex_action({"權/息":"息","權值+息值":"7.00"},"twse_ex")["cash"] == 7
    table = ('<table id="myTable"><thead>分割(反分割)比率</thead><tr><td>2026/12/02</td>'
             '<td>0053</td><td>元大科技市值</td><td>分割</td><td>2026/12/08</td>'
             '<td>8.00000000</td><td>試算</td><td>請點選</td></tr></table>')
    ratios=twse_split_ratios(table,date(2026,12,8))
    assert split_action({}, "twse_split", ratios, "0053")["ratio"] == 8
    assert split_action({}, "twse_split", {}, "0053")["unverified"]
    detail = ("<tr><th>每壹仟股換發新股票:</th><td>550&nbsp;股</td></tr>"
              "<tr><th>每股退還股款:</th><td>0 元/股</td></tr>"
              "<tr><th>現金增資總股數:</th><td>NA</td></tr>")
    assert reduction({"詳細資料":detail,"最後交易日之收盤價格":"21.55"},"tpex_reduction")["ratio"] == .55
    with pytest.raises(ValueError):
        official_rows({"stat":"Service unavailable"},"twse")


def test_unconfirmed_payment_is_receivable_and_fractional_lot_pauses():
    state={"cash":9900000,"positions":{"2330":{"qty":1000,"cost":100000,"close":100,"industry":"電子"}}}
    quote=dict(_market(),close=98,cash_per_share=2,ratio=1,pay_day=None)
    after=account_fund("SF01",state,{"2330":quote},{},"2026-12-11",rebalance=False,ready=False)
    assert after[0]["cash"] == state["cash"]
    assert after[1]["assets"] == 10_000_000 and after[1]["payment_unconfirmed"] == 2_000
    updated=account_fund("SF01",dict(after[0],positions=after[2]),{"2330":dict(_market(),close=98)}, {},
                         "2026-12-14",rebalance=False,ready=False)
    assert updated[0]["cash"] == state["cash"] and updated[1]["outstanding_cash"] == 2_000
    fractional=account_fund("SF01",state,{"2330":dict(quote,ratio=1.0005)},{},"2026-12-11",rebalance=False,ready=True)
    assert fractional[1]["status"]=="暫估淨值" and not fractional[0]["receivables"] and not fractional[4]


def test_fund_page_renders_every_tab_once_and_switches_without_reload():
    from shadow_fund_ui import TABS, render_fund
    batch = dict(day="2026-12-18", status="completed", time="19:01", coverage={})
    latest = {"SF05": dict(day="2026-12-18", assets=10_000_000, nav=10, cumulative=0, daily=0,
                           cash_weight=1, positions=0, founded="2026-12-17")}
    models = {key: {"batch": batch, "latest": latest, "series": [], "positions": [], "fills": [],
                    "decisions": [], "days": [], "report": {}} for key in TABS}
    html = render_fund(models, "SF05", "positions")
    assert html.count('class="sf-tabs"') == 1 and html.count("<div") == html.count("</div>")
    for key in TABS:
        assert f'data-sf-panel="{key}"' in html and f'data-sf-tab="{key}"' in html
    panels = {key: html.split(f'data-sf-panel="{key}"', 1)[1].split('class="sf-tabpanel"', 1)[0] for key in TABS}
    assert not panels["positions"].lstrip().startswith("hidden")
    assert all(panels[key].lstrip().startswith("hidden") for key in TABS if key != "positions")
    # Batch status once, above the tabs; key numbers first, the rest folded away.
    assert html.count("12/18 已更新") == 1 and "錢放在哪" in panels["overview"]
    assert "資產總值" in panels["overview"] and "更多數據" in panels["overview"]
    assert "目前 100% 現金，沒有持股" in panels["positions"] and "沒有調倉與成交" in panels["ledger"]


def test_shadow_tab_script_takes_the_click_before_the_router():
    script = open("static/shadow-fund.js", encoding="utf-8").read()
    assert "window.addEventListener('click'" in script and "}, true);" in script
    assert "history.replaceState(" in script and "event.stopPropagation();" in script
    css = open("static/shadow-fund.css", encoding="utf-8").read()
    assert "position:sticky;top:var(--sf-sticky-top,60px)" in css
    assert ".sf-tabpanel[hidden] {display:none!important}" in css
    main = main_source()
    assert '<script defer src="/static/shadow-fund.js?v=2"></script>' in main
    assert "body += render_fund(_shadow_fund_tabs(options, span)" in main



def test_selected_tab_uses_its_own_class():
    from shadow_fund_ui import TABS, render_fund
    models = {key: {"latest": {}} for key in TABS}
    html = render_fund(models, "SF01", "ledger")
    assert html.count('class="is-on"') == 1 and 'data-sf-tab="ledger" id="sf-tab-ledger" aria-controls="sf-panel-ledger" aria-current="page" class="is-on"' in html
    assert "item.classList.toggle('is-on', item === link);" in open("static/shadow-fund.js", encoding="utf-8").read()


def test_warmup_card_counts_complete_days_and_replaces_empty_positions():
    from shadow_fund_ui import TABS, render_fund
    latest = {"SF01": dict(day="2026-12-18", assets=10_000_000, cash_weight=1, positions=0)}
    models = {key: {"latest": latest, "ready_streak": 2, "positions": []} for key in TABS}
    html = render_fund(models, "SF01", "overview")
    positions = html.split('data-sf-panel="positions"', 1)[1].split('class="sf-tabpanel"', 1)[0]
    assert "再 8 天資料齊了就開始買" in html and "資料還在累積" in positions
    assert render_lab({"ready_streak": 2}).count('<i class="on"></i>') == 2
    assert "資料齊了就開始買" not in render_lab({"ready_streak": 10})
    # 最新一天等補算時不顯示歸零，已累積的天數留著，那一格標成待補。
    waiting = render_lab({"ready_streak": 0, "ready_pending": {"day": "2026-12-28", "streak": 6}})
    assert waiting.count('<i class="on"></i>') == 6 and waiting.count('<i class="wait"></i>') == 1
    assert "再 4 天" in waiting and "12/28 的 ETF 資料還沒到齊" in waiting


def test_report_time_is_readable_and_tab_script_ships_with_the_content():
    from shadow_fund_ui import stamp
    assert stamp("2026-12-18T19:01:00.633180+08:00") == "12/18 19:01"
    main = main_source()
    assert "'<script defer src=\"/static/shadow-fund.js?v=2\"></script>'" in main


def test_fund_list_is_one_ranking_table_sorted_by_return():
    latest = {"SF01": dict(day="2026-12-18", assets=9_900_000, cumulative=-0.01, cash_weight=0.2, nav=9.9),
              "SF03": dict(day="2026-12-18", assets=10_500_000, cumulative=0.05, cash_weight=0.1, nav=10.5)}
    html = render_lab({"latest": latest, "ready_streak": 10})
    assert "sf-tile" not in html and html.count('class="sf-rank-row') == 5
    assert html.index('data-code="SF03"') < html.index('data-code="SF01"') < html.index('data-code="SF02"')
    assert "未成立" in html and "現金 10%" in html


def test_empty_report_says_why_instead_of_empty_tables():
    from shadow_fund_ui import TABS, render_fund
    latest = {"SF02": dict(day="2026-12-18", assets=10_000_000, cash_weight=1)}
    models = {key: {"latest": latest, "ready_streak": 3, "report": {}, "fills": [], "decisions": []} for key in TABS}
    html = render_fund(models, "SF02", "report")
    report = html.split('data-sf-panel="report"', 1)[1].split('class="sf-tabpanel"', 1)[0]
    assert "目前沒有紀錄" not in report and "滿 10 個完整交易日才開始建倉" in report
    main = main_source()
    assert 'document.title="影子基金｜台股 BOT"' in main


def test_rules_are_drawn_from_the_policy_numbers():
    html = render_lab({})
    assert html.count('class="sfx-rule"') == 5 and html.count('class="sfx-art ') == 5 and html.count('class="sfx-logo ') == 5
    assert f"信念 {POLICY['entry']} 分以上才買" in html and f"信念低於 {POLICY['exit']} 分" in html
    assert "比成本低 15%" in html and "2,000 萬以上" in html
    leading = render_lab({}, "SF02", "strategy")
    assert "有新訊號就買" in leading and "最多抱約 20 個交易日" in leading
    assert "20 個交易日" not in render_lab({}, "SF03", "strategy")


def test_allocation_adds_up_and_folds_small_industries():
    from shadow_fund_figures import shares
    rows = shares({f"產業{index}": .1 for index in range(8)}, .2)
    assert len(rows) == 7 and rows[-1][0] == "現金" and abs(sum(row[1] for row in rows) - 1) < 1e-9
    assert shares({}, 1) == [("現金", 1, "cash")]


def _fill(symbol, action, gross, **extra):
    return dict(symbol=symbol, action=action, qty=1000, price=gross / 1000, gross=gross, fees=10, tax=0, slippage=5,
                day="2026-12-28", **extra)


def test_daily_report_says_what_was_traded_and_why():
    fills = [_fill("1519", "出清", 700_000), _fill("2603", "加碼", 200_000), _fill("2330", "出清", 100_000)]
    decisions = [dict(symbol="1519", status="已成交", score=31, previous=.07, actual=0),
                 dict(symbol="2603", status="已成交", score=97, previous=.10, actual=.12),
                 dict(symbol="2330", status="已成交", score=88, previous=.01, actual=0, reason="持股成本風控"),
                 dict(symbol="3017", status="非定期調倉日", score=80, previous=.07, actual=.07),
                 dict(symbol="2454", status="停牌、漲跌停或成交條件未確認", score=90, previous=0, actual=0)]
    model = dict(latest={"SF05": dict(day="2026-12-28", assets=1e7, cash_weight=.7, cumulative=0)}, ready_streak=10,
                 fills=fills, decisions=decisions, days=["2026-12-28", "2026-12-24", "2026-12-23"],
                 report=dict(day="2026-12-24", assets=1e7, cash_weight=.7, reason="依策略、緩衝與成交限制檢查"))
    html = render_lab(model, "SF05", "report", names={"1519": "華城"})
    assert "買進 1 檔，賣出 2 檔" in html and "華城" in html
    assert "信念 31 分，不到 50 分" in html and "信念 97 分" in html and "比成本低太多，停損" in html
    assert html.index("加碼</i>") < html.index("出清</i>")
    assert "3017" not in html  # 沒動的持股不列，想買沒買到的要說
    assert "想買賣但沒成交" in html and "2454" in html and "停牌或漲跌停，沒成交" in html
    assert "‹ 12/23" in html and "12/28 ›" in html and "12/24 週四" in html
    assert html.count("<div") == html.count("</div>")


def test_front_page_lists_what_each_fund_traded_today():
    latest = {code: dict(day="2026-12-28", assets=1e7, cash_weight=.7, cumulative=.01) for code in FUNDS}
    today = [dict(fund="SF02", symbol="2881", action="新增", gross=9e5, previous=None, actual=.09)]
    html = render_lab({"latest": latest, "today": today}, names={"2881": "富邦金"})
    assert "富邦金" in html and "0.0% 到 9.0%" in html and "lab_tab=report" in html
    assert "共識擴散、連續增持、逆勢信念、BOT 綜合策略沒有買賣" in html
    assert "五檔都沒有買賣" in render_lab({"latest": latest, "today": []})
