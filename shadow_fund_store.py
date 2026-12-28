"""PostgreSQL transactions and read models for the Shadow Fund lab."""

from datetime import timedelta
from hashlib import sha256
from json import dumps
from os import environ

from psycopg2.extras import Json, execute_values

from shadow_fund import (
    DISCLAIMER, FUNDS, POLICY, VERSION, account_fund, advance_episodes, rank_leaders, signals_by_stock, total_return,
)
from shadow_fund_inputs import BENCHMARK, build_inputs, normalize_session, read_saved

LOCK_ID = 584120934
PAGE_SIZE = 30


def enabled(flag):
    return environ.get(flag.upper(), "").lower() in {"1", "true"}


def clock_slot(now):
    minute = now.hour*60 + now.minute
    if 1130 <= minute < 1140:
        return "preflight"
    if 1140 <= minute <= 1170:
        return "final" if minute == 1170 else "retry" if minute >= 1155 else "primary"
    return None


def load_state(cursor, fund):
    cursor.execute("SELECT day, state FROM shadow_fund_day WHERE fund = %s ORDER BY day DESC LIMIT 1", (fund,))
    latest = cursor.fetchone()
    if not latest:
        return None, dict(cash=POLICY["starting_cash"], positions={})
    day, state = latest
    cursor.execute("SELECT symbol, data FROM shadow_position_day WHERE fund = %s AND day = %s", (fund, day))
    return day, dict(state, positions=dict(cursor.fetchall()))


def insert_rows(cursor, sql, rows):
    if rows:
        execute_values(cursor, sql, rows, page_size=150)


def episodes_recent(cursor, start):
    cursor.execute("SELECT data FROM shadow_episode WHERE day >= %s ORDER BY day", (start,))
    return [row[0] for row in cursor.fetchall()]


def advance_research(cursor, new_inputs, cutoff):
    dates, symbols, history, products, nav, markets, fund_actions, _ = new_inputs
    cursor.execute("SELECT day::text, session_no, ready FROM shadow_signal_day WHERE day >= %s ORDER BY day",
                   (dates[0],))
    rows = cursor.fetchall()
    saved = {day: number for day, number, _ in rows}
    complete = {day: ready for day, _, ready in rows}
    latest = max(saved, default=None)
    start_index = max(21, dates.index(latest) + 1 if latest in dates else len(dates) - 21)
    # 上一個交易日若只是因為資料晚到而打斷連續完整天數，用現在已到齊的資料重算那一天。
    if latest in dates[1:-1] and not complete[latest] and complete.get(dates[dates.index(latest) - 1]):
        start_index = dates.index(latest)
    if not saved:
        cursor.execute("SELECT COALESCE(MAX(session_no),0) FROM shadow_signal_day")
        base = cursor.fetchone()[0] + 1 - start_index
    else:
        base = saved[latest] - dates.index(latest)
    if start_index == len(dates):
        return saved[dates[-1]]
    # SQL retains only event summaries. Old episodes are used for metrics, not replayed.
    from datetime import date
    old_episodes = episodes_recent(cursor, date.fromisoformat(dates[start_index]) - timedelta(days=330))
    states = {(row["day"], row["symbol"]): row for row in old_episodes}
    latest_by_symbol = {row["symbol"]: row for row in old_episodes}
    cursor.execute("SELECT session_no,ready FROM shadow_signal_day WHERE day >= %s",
                   (date.fromisoformat(dates[start_index]) - timedelta(days=330),))
    evidence = dict(cursor.fetchall())
    for index in range(start_index, len(dates)):
        day, preceding = dates[index], dates[index-1]
        session = base+index
        rows, coverage, ready, digest = normalize_session(
            day, preceding, history, products, nav, markets[day], cutoff,
            dates[:index+1], fund_actions[day])
        rows = [row for row in rows if row["symbol"] in symbols]
        benchmark = markets[day].get(BENCHMARK, {}).get("relative")
        cursor.execute("""INSERT INTO shadow_signal_day VALUES (%s,%s,%s,%s,%s,%s)
                          ON CONFLICT(day) DO UPDATE SET ready=EXCLUDED.ready, source_hash=EXCLUDED.source_hash,
                          coverage=EXCLUDED.coverage, benchmark_relative=EXCLUDED.benchmark_relative""",
                       (day, session, ready, digest, Json(coverage), benchmark))
        cursor.execute("DELETE FROM shadow_etf_event WHERE day=%s", (day,))
        insert_rows(cursor, "INSERT INTO shadow_etf_event(day,symbol,etf,details) VALUES %s",
                    [(day, row["symbol"], row["etf"], Json(row)) for row in rows])
        for (event_day, symbol), event in states.items():
            horizon = session-event["session"]
            if horizon not in (5, 10, 20) or index < horizon:
                continue
            sessions = dates[index-horizon+1:index+1]
            stock = total_return([markets[d].get(symbol) for d in sessions])
            bench = total_return([markets[d].get(BENCHMARK) for d in sessions])
            if stock is None or bench is None:
                continue
            event["excess"][str(horizon)] = 100*(stock-bench)
            cursor.execute("UPDATE shadow_episode SET data=%s WHERE day=%s AND symbol=%s",
                           (Json(event), event_day, symbol))

        before = rank_leaders(states.values(), session-1, coverage=evidence)
        evidence[session] = ready
        # Individual verified observations remain visible when aggregate coverage is low.
        # An incomplete session does not start or qualify an episode.
        if ready:
            for event in advance_episodes(day, session, rows, latest_by_symbol, before):
                key = event["day"], event["symbol"]
                states[key] = event
                latest_by_symbol[event["symbol"]] = event
                cursor.execute("""INSERT INTO shadow_episode VALUES (%s,%s,%s)
                                  ON CONFLICT(day,symbol) DO UPDATE SET data=EXCLUDED.data""",
                               (*key, Json(event)))
        if index == len(dates)-1:
            for window in (90, 180):
                metrics = rank_leaders(states.values(), session, window, coverage=evidence)
                insert_rows(cursor, "INSERT INTO shadow_leader_day VALUES %s",
                            [(day, window, etf, Json(row)) for etf, row in metrics.items()])
    return base+len(dates)-1


def read_signal_window(cursor, dates, market):
    cursor.execute("SELECT day::text, ready, coverage FROM shadow_signal_day WHERE day=ANY(%s::date[])", (dates,))
    coverage = {day: (ready, evidence) for day, ready, evidence in cursor.fetchall()}
    cursor.execute("""SELECT day::text, details FROM shadow_etf_event WHERE day=ANY(%s::date[])
                      AND abs((details->>'bps')::double precision) >= %s""", (dates, POLICY["bps"]))
    grouped = {day: [] for day, value in coverage.items() if value[0]}
    for day, row in cursor.fetchall():
        if day in grouped:
            grouped[day].append(row)
    for day in dates:
        if day in grouped:
            evidence = coverage[day][1]
            # Validation combines coverage with per-stock unverified evidence.
            grouped[day] = {
                "events": grouped[day], "observed": evidence["comparable"],
                "invalid": evidence["invalid"], "expected": evidence["expected"],
            }
    latest = coverage.get(dates[-1], (False, {}))
    for symbol, quote in market.items():
        eligible = latest[1].get("comparable", 0)
        missing = latest[1].get("invalid", {}).get(symbol, 0)
        quote["coverage"] = max(0, eligible-missing)/max(1, latest[1].get("expected", 0))
    return [grouped.get(day) for day in dates], latest


def process_batch(conn, now, *, previous, is_open, industry, leader_on, funds_on, clock=None):
    """Run at most once per trading date. One transaction publishes all five books."""
    slot = clock_slot(now)
    if slot is None or not is_open(now.date()) or not (leader_on or funds_on):
        return "outside_session"
    day = now.date().isoformat()
    cutoff = now
    with conn:
        with conn.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", (LOCK_ID,))
            if not cursor.fetchone()[0]:
                return "running"
            cursor.execute("SELECT status, coverage FROM shadow_batch WHERE day=%s", (day,))
            existing = cursor.fetchone()
            if existing and (existing[0] in {"completed", "incomplete"} or existing[1].get("slot") == slot):
                return existing[0]
            from shadow_fund_actions import REPORTS, SOURCE_PREFIX
            source_key = SOURCE_PREFIX + day
            saved = read_saved(cursor, ("active_etf_dashboard_v1", "active_etf_holdings_sync_status", source_key), cutoff)
            source_status = saved.get(source_key, (None,None,{}))[2].get("coverage", {})
            official_ready = set(source_status) == set(REPORTS) and all(source_status.values())
            catalog = saved.get("active_etf_dashboard_v1", (None, None, {}))[2]
            sync = saved.get("active_etf_holdings_sync_status", (None, None, {}))[2]
            if slot == "preflight":
                return persist_status(cursor, day, now, slot, "waiting",
                                      {"scan": sync.get("target_day"), "current": sync.get("current"),
                                       "comparable": sync.get("comparable"), "quote_day": sync.get("quote_day"),
                                       "corporate_actions": source_status})
            if not catalog.get("products") or sync.get("target_day") != day:
                if slot != "final":
                    return persist_status(cursor, day, now, slot, "waiting", {"reason": "等待既有掃描"})
            if not funds_on:
                books = {}
            else:
                books = {fund: load_state(cursor, fund) for fund in FUNDS}
                if any(prior and prior.isoformat() >= day for prior, _ in books.values()):
                    return "already_booked"
            held = {symbol for _, book in books.values() for symbol in book["positions"]}
            inputs = build_inputs(cursor, day, cutoff, catalog, industry, previous, held)
            dates, symbols, history, products, nav, markets, fund_actions, factors = inputs
            market = markets[day]
            _, coverage, disclosure_ready, digest = normalize_session(
                day, dates[-2], history, products, nav, market, cutoff, dates, fund_actions[day])
            coverage["corporate_actions"] = source_status
            ready = bool(disclosure_ready and any(code != BENCHMARK for code in market)
                         and sync.get("target_day") == day and official_ready)
            digest = sha256(dumps([digest, market, factors], sort_keys=True).encode()).hexdigest()
            if not ready and slot != "final":
                return persist_status(cursor, day, now, slot, "waiting", coverage, digest)

            session = advance_research(cursor, inputs, cutoff)
            window, _ = read_signal_window(cursor, dates[-20:], market)
            episodes = {row["symbol"]: row for row in episodes_recent(cursor, dates[-21])}
            cursor.execute("""SELECT EXISTS(SELECT 1 FROM shadow_leader_day WHERE day=%s
                              AND window_sessions=90 AND data->>'score' IS NOT NULL)""", (day,))
            mature_leader_data = cursor.fetchone()[0]
            signals = signals_by_stock(window, symbols & market.keys(), market, episodes, factors,
                                       session, coverage["comparable"],
                                       leader_data_ready=mature_leader_data) if ready else {}
            completed = "completed" if ready else "incomplete"
            published = clock() if clock else now
            persist_status(cursor, day, published, slot, completed, coverage, digest)
            next_day = now.date() + timedelta(days=1)
            while not is_open(next_day):
                next_day += timedelta(days=1)
            weekly = next_day.isocalendar()[:2] != now.date().isocalendar()[:2]
            for fund, (prior, book) in books.items():
                if not ready and not prior:
                    continue
                if prior and prior.isoformat() != dates[-2]:
                    for position in book["positions"].values():
                        position.setdefault("unreconciled", dates[-2])
                state, result, positions, decisions, fills, entries = account_fund(
                    fund, book, market, signals, day, rebalance=not prior or weekly, ready=ready, sessions=dates)
                benchmark_index = None
                benchmark_base = book.get("benchmark_base")
                if not prior and market.get(BENCHMARK, {}).get("close"):
                    benchmark_index = 1
                if benchmark_base and benchmark_base["day"] in dates[:-1]:
                    index = dates.index(benchmark_base["day"])
                    relative = total_return([markets[session].get(BENCHMARK) for session in dates[index+1:]])
                    if relative is not None:
                        benchmark_index = benchmark_base["index"]*(1+relative)
                state["benchmark_base"] = (dict(day=day,index=benchmark_index)
                                            if benchmark_index is not None else benchmark_base)
                result.update(benchmark=benchmark_index-1 if benchmark_index is not None else None,
                              founded=book.get("founded", day), version=VERSION, source_hash=digest,
                              accounting_policy=POLICY, execution_model=DISCLAIMER, updated=published.isoformat(), ready=ready)
                state["founded"] = result["founded"]
                store_book(cursor, day, fund, state, result, positions, decisions, fills, entries, published)
    return completed


def persist_status(cursor, day, now, slot, status, coverage, digest=None):
    cursor.execute("""INSERT INTO shadow_batch VALUES (%s,%s,%s,%s,%s,%s)
                      ON CONFLICT(day) DO UPDATE SET status=EXCLUDED.status, source_hash=EXCLUDED.source_hash,
                      coverage=EXCLUDED.coverage, completed_at=EXCLUDED.completed_at""",
                   (day, VERSION, status, digest, Json(dict(coverage, slot=slot)), now))
    return status


def record_skipped_close(conn, now, reason):
    """Record a missed close without running the trading engine."""
    coverage = Json({"slot": "final", "close_skipped": reason})
    with conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", (LOCK_ID,))
            if not cursor.fetchone()[0]:
                return
            cursor.execute("""INSERT INTO shadow_batch (day, version, status, coverage, completed_at)
                              VALUES (%s, %s, 'incomplete', %s, %s)
                              ON CONFLICT (day) DO UPDATE
                              SET status=EXCLUDED.status, coverage=shadow_batch.coverage || EXCLUDED.coverage,
                                  completed_at=EXCLUDED.completed_at
                              WHERE shadow_batch.status='waiting'""", (now.date(), VERSION, coverage, now))


def store_book(cursor, day, fund, state, summary, positions, decisions, fills, entries, now):
    cursor.execute("INSERT INTO shadow_fund_day VALUES (%s,%s,%s,%s)", (day, fund, Json(state), Json(summary)))
    for table, records in (
        ("shadow_position_day", positions),
        ("shadow_decision", {symbol: row for symbol, row in decisions.items()
                             if symbol in positions or row["quantity_before"] or row["allowed"]}),
        ("shadow_fill", {row["symbol"]: dict(row, id=f"{fund}:{day}:{row['symbol']}",
                                            effective_at=now.isoformat(), processed_at=now.isoformat()) for row in fills}),
    ):
        insert_rows(cursor, f"INSERT INTO {table} VALUES %s",
                    [(fund, day, symbol, Json(row)) for symbol, row in records.items()])
    entries = entries + [dict(symbol=row["symbol"], kind=row["action"], amount=row["cash_delta"]) for row in fills]
    insert_rows(cursor, "INSERT INTO shadow_cash_event VALUES %s",
                [(fund, day, sequence, Json(row)) for sequence, row in enumerate(entries)])


def read_funds(cursor, *, fund=None, tab="overview", day=None, symbol=None, page=1, span=250):
    where = "WHERE fund=%s" if fund else ""
    cursor.execute(f"""SELECT DISTINCT ON (fund) fund, day::text, state, summary
                      FROM shadow_fund_day {where} ORDER BY fund, day DESC""", (fund,) if fund else ())
    latest = {key: dict(summary, day=date, cash=state["cash"], realized=state.get("realized"),
                        costs=state.get("costs")) for key, date, state, summary in cursor.fetchall()}
    model = {"latest": latest, "disclaimer": DISCLAIMER}
    cursor.execute("""SELECT day::text,
                             CASE WHEN status='waiting' AND
                                  (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Taipei') >= day + time '19:31'
                                  THEN 'expired' ELSE status END,
                             coverage,
                             to_char(completed_at AT TIME ZONE 'Asia/Taipei', 'HH24:MI')
                      FROM shadow_batch ORDER BY day DESC LIMIT 1""")
    batch = cursor.fetchone()
    if batch:
        model["batch"] = dict(day=batch[0], status=batch[1], coverage=batch[2], time=batch[3])
    # 連續幾個交易日的資料完整：策略要滿 10 天才開始評分建倉。
    cursor.execute("SELECT day::text, ready FROM shadow_signal_day ORDER BY day DESC LIMIT 11")
    signal_days = cursor.fetchall()

    def complete_run(rows):
        return next((index for index, (_, ready) in enumerate(rows) if not ready), len(rows))

    model["ready_streak"] = complete_run(signal_days)
    # 最新一天不完整、但前一天還是完整的：下次結帳會重算那一天（見 advance_research）。
    if signal_days and not signal_days[0][1] and complete_run(signal_days[1:]):
        model["ready_pending"] = {"day": signal_days[0][0], "streak": complete_run(signal_days[1:])}
    if tab in {"overview", "performance"}:
        cursor.execute(f"""SELECT fund, day::text, summary FROM (
                          SELECT fund,day,summary,row_number() OVER(PARTITION BY fund ORDER BY day DESC) AS n
                          FROM shadow_fund_day {where}) AS recent WHERE n <= %s ORDER BY day, fund""",
                       (fund, span) if fund else (span,))
        model["series"] = [dict(summary, fund=key, day=date) for key, date, summary in cursor.fetchall()]
    if not fund and latest:
        # 首頁的「今天的操作日報」：五檔基金最近一個交易日的成交。
        cursor.execute("""SELECT f.fund, f.symbol, f.data->>'action', (f.data->>'gross')::float,
                                 (d.data->>'previous')::float, (d.data->>'actual')::float
                          FROM shadow_fill f LEFT JOIN shadow_decision d USING (fund, day, symbol)
                          WHERE f.day=%s ORDER BY f.fund, f.symbol""", (max(row["day"] for row in latest.values()),))
        model["today"] = [dict(zip(("fund", "symbol", "action", "gross", "previous", "actual"), row))
                          for row in cursor.fetchall()]
    if not fund or fund not in latest or tab not in {"positions", "report", "ledger"}:
        return model
    chosen = day or latest[fund]["day"]
    cursor.execute("SELECT summary FROM shadow_fund_day WHERE fund=%s AND day=%s", (fund, chosen))
    summary = cursor.fetchone()
    model["report"] = dict(summary[0], day=chosen) if summary else None
    model["days"] = []
    if tab == "report":
        cursor.execute("SELECT day::text FROM shadow_fund_day WHERE fund=%s ORDER BY day DESC LIMIT 60", (fund,))
        model["days"] = [row[0] for row in cursor.fetchall()]
    if tab == "positions":
        cursor.execute("""SELECT p.symbol,p.data,d.data FROM shadow_position_day p
                          LEFT JOIN shadow_decision d USING (fund, day, symbol)
                          WHERE p.fund=%s AND p.day=%s ORDER BY (p.data->>'weight')::float DESC,p.symbol LIMIT %s OFFSET %s""",
                       (fund, chosen, PAGE_SIZE+1, (page-1)*PAGE_SIZE))
        model["positions"] = [dict(data, symbol=code, decision=decision or {}) for code, data, decision in cursor.fetchall()]
        if symbol:
            cursor.execute("""SELECT day::text,data->'score' FROM shadow_decision WHERE fund=%s AND symbol=%s
                              ORDER BY day DESC LIMIT 90""", (fund, symbol))
            model["scores"] = list(reversed(cursor.fetchall()))
    if tab == "ledger":
        cursor.execute("""SELECT day::text, data FROM shadow_fill WHERE fund=%s
                          ORDER BY day DESC,symbol LIMIT %s OFFSET %s""", (fund,PAGE_SIZE+1,(page-1)*PAGE_SIZE))
    elif tab == "report":
        cursor.execute("""SELECT day::text,data FROM shadow_fill WHERE fund=%s AND day=%s ORDER BY symbol
                          LIMIT %s OFFSET %s""", (fund,chosen,PAGE_SIZE+1,(page-1)*PAGE_SIZE))
    if tab in {"report", "ledger"}:
        model["fills"] = [dict(data, day=date) for date, data in cursor.fetchall()]
    if tab == "report":
        cursor.execute("""SELECT symbol, data FROM shadow_decision WHERE fund=%s AND day=%s
                          ORDER BY (data->>'status' IN ('已成交','部分成交')) DESC,
                                   (data->>'previous')::float DESC NULLS LAST, symbol
                          LIMIT %s OFFSET %s""", (fund,chosen,PAGE_SIZE+1,(page-1)*PAGE_SIZE))
        model["decisions"] = [dict(data, symbol=code) for code, data in cursor.fetchall()]
    return model


def read_leaders(cursor, *, etf=None, symbol=None, window=90, signals=False, page=1):
    cursor.execute("SELECT max(day) FROM shadow_signal_day")
    day = cursor.fetchone()[0]
    if not day:
        return {}
    if symbol:
        cursor.execute("""SELECT data FROM shadow_episode WHERE symbol=%s ORDER BY day DESC LIMIT %s OFFSET %s""",
                       (symbol, PAGE_SIZE+1, (page-1)*PAGE_SIZE))
        episodes = [row[0] for row in cursor.fetchall()]
        cursor.execute("""SELECT details FROM shadow_etf_event WHERE symbol=%s ORDER BY day DESC, etf
                          LIMIT %s OFFSET %s""", (symbol,PAGE_SIZE+1,(page-1)*PAGE_SIZE))
        return dict(day=str(day), episodes=episodes, observations=[row[0] for row in cursor.fetchall()])
    latest_metrics = """SELECT DISTINCT ON (etf) etf,data FROM shadow_leader_day
                        WHERE day=(SELECT max(day) FROM shadow_leader_day WHERE window_sessions=%s) AND window_sessions=%s"""
    cursor.execute(latest_metrics + " ORDER BY etf", (window, window))
    metrics = dict(cursor.fetchall())
    if etf:
        cursor.execute("""SELECT data FROM shadow_episode WHERE EXISTS (
                          SELECT 1 FROM jsonb_array_elements(data->'members') member WHERE member->>'etf'=%s)
                          ORDER BY day DESC,symbol LIMIT %s OFFSET %s""", (etf,PAGE_SIZE+1,(page-1)*PAGE_SIZE))
    elif signals:
        cursor.execute("""SELECT data FROM shadow_episode WHERE day >= %s - 20 AND EXISTS (
                          SELECT 1 FROM jsonb_array_elements(data->'members') member WHERE member->>'day'=%s)
                          ORDER BY day DESC,symbol LIMIT %s""", (day,str(day),PAGE_SIZE))
    else:
        return dict(day=str(day), metrics=metrics)
    events = [row[0] for row in cursor.fetchall()]
    if signals:
        events = [row for row in events if any(member["day"] == str(day) for member in row["members"])][:PAGE_SIZE]
    return dict(day=str(day), metrics=metrics, episodes=events)


def read_open_symbols(cursor):
    cursor.execute("""SELECT DISTINCT p.symbol FROM shadow_position_day p
                      JOIN (SELECT fund,max(day) AS day FROM shadow_fund_day GROUP BY fund) latest USING (fund, day)""")
    return {symbol for symbol, in cursor.fetchall()}
