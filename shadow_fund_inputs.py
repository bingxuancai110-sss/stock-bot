"""Reuse saved issuer disclosures and market archives, without request-time fetching."""

from collections import defaultdict
from datetime import datetime
from hashlib import sha256
from json import dumps
from statistics import pstdev
from math import log

from active_etf_intelligence import full_disclosures
from active_etf_tracker import NAV, SITCA_NAV
from shadow_fund import POLICY, numeric, point_change, positive, total_return
from shadow_fund_actions import SOURCE_PREFIX

ACTION_SOURCE = "shadow:verified-actions:"
BENCHMARK = "0050"


def read_saved(cursor, keys, cutoff, day=None):
    """給 day 時只下載那一天的資料，別天的整包行情不必傳回來再丟掉。"""
    cursor.execute("""SELECT snapshot_key, data_date, computed_at, payload
                      FROM shared_data_snapshots
                      WHERE snapshot_key = ANY(%s) AND computed_at <= %s"""
                   + (" AND data_date = %s" if day else ""),
                   (list(keys), cutoff, day) if day else (list(keys), cutoff))
    return {key: (str(day), stamp, payload) for key, day, stamp, payload in cursor.fetchall()}


def observed_disclosures(cursor, products, cutoff):
    """Preserve each issuer's known-at time, including on the initial bootstrap."""
    from active_etf_intelligence import PREFIX
    from industry_map_store import IndustryStore

    history = {}
    for etf in products:
        raw = read_saved(cursor, ("active_etf_holdings:" + etf, PREFIX + "input:" + etf), cutoff)
        fallback = raw.get("active_etf_holdings:" + etf)
        archive = raw.get(PREFIX + "input:" + etf)
        versions = defaultdict(list)
        if fallback:
            for day, item in full_disclosures(etf, fallback[2].get("history", [])).items():
                if item.get("obtained_at"):
                    versions[day].append((item["obtained_at"], item))
        if archive:
            for day, records in IndustryStore.unpack(archive[2]).get("disclosures", {}).items():
                for record in records:
                    if record.get("observed_live") and record.get("obtained_at"):
                        versions[day].append((record["obtained_at"], record["snapshot"]))
        history[etf] = versions
    return history


def select_disclosure(versions, day, cutoff):
    eligible = []
    for observed, snapshot in versions.get(day, []):
        try:
            stamp = datetime.fromisoformat(observed)
            if stamp.tzinfo is not None and stamp <= cutoff:
                eligible.append((stamp, snapshot))
        except (TypeError, ValueError):
            continue
    return max(eligible, key=lambda row: row[0], default=(None, None))


def market_session(cursor, day, cutoff, universe):
    from active_etf_tracker import day_text
    from industry_map import ARCHIVE_PREFIX
    from industry_map_store import IndustryStore

    action_key = ACTION_SOURCE + day
    exchange_key = SOURCE_PREFIX + day
    keys = [action_key, exchange_key, *(f"{ARCHIVE_PREFIX}{market}:{day}" for market in ("twse", "tpex")),
            *(f"official_daily_close_quotes:{market}" for market in ("twse", "tpex"))]
    records = read_saved(cursor, keys, cutoff, day)
    quotes = {}
    for key, (data_day, _, payload) in records.items():
        if data_day != day or key in {action_key, exchange_key}:
            continue
        if key.startswith(ARCHIVE_PREFIX):
            saved = IndustryStore.unpack(payload)
            if saved.get("day") == day:
                quotes.update({symbol: row for symbol, row in saved.get("quotes", {}).items() if symbol in universe})
                if saved.get("etf_benchmark") and BENCHMARK in universe:
                    quotes[BENCHMARK] = saved["etf_benchmark"]
        elif day_text(payload.get("day")) == day:
            for symbol, row in payload.get("quotes", {}).items():
                if symbol in universe and row.get("close_is_final") and day_text(row.get("close_date")) == day:
                    quotes[symbol] = [row.get("pct"), row.get("close"), row.get("volume"),
                                      row.get("turnover"), row.get("issued_shares")]
    package = records.get(action_key)
    manual = package[2] if package and package[0] == day else {}
    source = records.get(exchange_key)
    exchange = source[2] if source and source[0] == day else {}
    actions = {key: {**exchange.get(key, {}), **manual.get(key, {})} for key in ("stocks", "funds")}
    return quotes, actions


def verified_quote(previous, current, action, *, allow_no_issue=False):
    close = positive(current[1]) if current else None
    old_close = positive(previous[1]) if previous else None
    if not close:
        return {}
    pct = numeric(current[0])
    volume = positive(current[2])
    old_issued = positive(previous[4]) if previous and len(previous) > 4 else None
    issued = positive(current[4]) if len(current) > 4 else None
    ratio, cash, pay_day = 1, 0, None
    verified = bool(old_close and pct is not None and (allow_no_issue or (old_issued and issued and abs(issued / old_issued - 1) < .005))
                    and abs((close / old_close - 1) * 100 - pct) <= .12)
    if action:
        ratio, cash = positive(action.get("ratio")), numeric(action.get("cash"))
        pay_day = action.get("pay_day")
        verified = bool(action.get("source") and not action.get("unverified") and ratio and cash is not None and cash >= 0)
    reference = positive((action or {}).get("reference_before")) or old_close
    relative = (close*ratio+cash)/reference if verified and reference else None
    return dict(close=close, relative=relative, ratio=ratio, cash_per_share=cash, pay_day=pay_day,
                cash_kind=(action or {}).get("cash_kind") or "dividend",
                action_verified=verified, tradable=bool(volume and verified),
                limit_up=pct is None or pct >= 9.5, limit_down=pct is None or pct <= -9.5,
                volume=volume, turnover=positive(current[3]))


def normalize_session(day, previous, history, products, nav, prices, cutoff, calendar, fund_actions=None):
    candidates = [etf for etf, meta in products.items() if meta.get("listed") and meta["listed"] <= previous]
    comparable = []
    rejected = {}
    rows = []
    revisions = []
    invalid = defaultdict(int)
    for etf in sorted(candidates):
        versions = history.get(etf, {})
        seen_before, before = select_disclosure(versions, previous, cutoff)
        seen_after, after = select_disclosure(versions, day, cutoff)
        if not before or not after:
            rejected[etf] = "欠缺連續兩個有效揭露日"
            continue
        nav_before, nav_after = nav.get(etf, {}).get(previous, {}), nav.get(etf, {}).get(day, {})
        units_before = positive(nav_before.get("units"))
        units = positive(nav_after.get("units"))
        value = positive(nav_after.get("nav"))
        # MIS documents d as current minus previous trading-day issued units.
        # Use it only for this observation, never to write a historical NAV point.
        if (not units_before and units and nav_after.get("day") == day
                and nav_after.get("units_source") == NAV and nav_after.get("source") == SITCA_NAV):
            delta = numeric(nav_after.get("units_change"))
            if delta is not None and delta.is_integer():
                units_before = positive(units - delta)
        fund_ratio = (fund_actions or {}).get(etf, 1)
        if not all((units_before, units, value, positive(fund_ratio))) or not .5 < units/(units_before*fund_ratio) < 2:
            rejected[etf] = "基金單位數、淨值或基金分割尚未核對"
            continue
        comparable.append(etf)
        revisions.append((etf, seen_before.isoformat(), seen_after.isoformat(), units_before, units, value,
                          sha256(dumps([before, after], sort_keys=True).encode()).hexdigest()))
        left, right = before["rows"], after["rows"]
        previous_twenty = [select_disclosure(versions, session, cutoff)[1] for session in calendar[-21:-1]]
        for symbol in sorted(left.keys() | right.keys()):
            quote = prices.get(symbol) or {}
            old = numeric((left.get(symbol) or {}).get("shares", 0))
            new = numeric((right.get(symbol) or {}).get("shares", 0))
            if old is None or new is None:
                invalid[symbol] += 1
                continue
            change = point_change(old, new, units_before, units, value, quote.get("close"),
                                  stock_ratio=quote.get("ratio") if quote.get("action_verified") else None,
                                  fund_ratio=fund_ratio)
            raw = new-old
            adjusted, bps = change[1:] if change else (None,None)
            if change is None:
                invalid[symbol] += 1
            layout = old == 0 and new > 0 and bps is not None and bps >= POLICY["bps"] and len(
                previous_twenty) == 20 and all(item is not None and symbol not in item["rows"] for item in previous_twenty)
            if raw or (bps is not None and abs(bps) >= POLICY["bps"]):
                rows.append(dict(day=day, etf=etf, symbol=symbol, industry=quote.get("industry","未分類"),
                                 raw=raw, adjusted=adjusted, bps=bps, new_layout=layout,
                                 weight=(right.get(symbol) or {}).get("weight", 0),
                                 status="出清" if new == 0 else "首次布局" if layout else
                                 "首次觀測持股" if old == 0 else "增持" if raw > 0 else "減持" if raw < 0 else "配置變動",
                                 observed_at=seen_after.isoformat(), source=after["source"]))
    coverage = dict(expected=len(candidates), comparable=len(comparable), eligible=comparable, rejected=rejected,
                    invalid=dict(invalid))
    ready = len(comparable) >= POLICY["minimum_etfs"] and len(comparable) >= len(candidates) * POLICY["minimum_coverage"]
    digest = sha256(dumps([revisions, rows, coverage], sort_keys=True).encode()).hexdigest()
    return rows, coverage, ready, digest


def session_dates(day, previous, count):
    days = [day]
    while len(days) < count:
        days.append(previous(days[-1]))
    return list(reversed(days))


def build_inputs(cursor, day, cutoff, catalog, industry, previous, held):
    products = {etf: row for etf, row in catalog.get("products", {}).items() if row.get("kind") == "台股"}
    nav = {etf: {item["day"]: item for item in catalog.get("history", {}).get(etf, [])}
           for etf in products}
    for etf, item in catalog.get("published_nav", {}).items():
        if etf in nav and item.get("day"):
            nav[etf].setdefault(item["day"], item)
    dates = session_dates(day, previous, 51)
    history = observed_disclosures(cursor, products, cutoff)
    symbols = held | {symbol for versions in history.values() for candidate in dates[-31:]
                      for _, snapshot in versions.get(candidate, []) for symbol in snapshot["rows"]
                      if len(symbol) == 4 and symbol.isdigit() and not symbol.startswith("00")}
    distribution = read_saved(cursor, ("etf_distribution_history",), cutoff).get("etf_distribution_history")
    cash_actions = {row["ex_date"]: dict(source=row.get("source"), ratio=1, cash=row.get("amount"),
                                          pay_day=row.get("payment_date"))
                    for row in ((distribution[2].get(BENCHMARK) or {}).get("records", []) if distribution else [])
                    if row.get("ex_date")}
    market_days = {}
    fund_actions = {}
    past_quotes = {}
    for session in dates:
        quotes, actions = market_session(cursor, session, cutoff, symbols | {BENCHMARK})
        normalized = {}
        for symbol, row in quotes.items():
            action = actions.get("stocks", {}).get(symbol)
            if symbol == BENCHMARK:
                split = actions.get("funds", {}).get(symbol)
                distribution_action = cash_actions.get(session)
                if split:
                    action = dict(split, cash=0) if not distribution_action else {"unverified": "同日分割配息待核對"}
                elif distribution_action:
                    action = distribution_action
            item = verified_quote(past_quotes.get(symbol), row, action, allow_no_issue=symbol == BENCHMARK)
            if item:
                normalized[symbol] = dict(item, industry=industry.get(symbol, "未分類"))
        market_days[session] = normalized
        fund_actions[session] = {etf: positive(data.get("ratio")) if not data.get("unverified") else None
                                 for etf, data in actions.get("funds", {}).items()}
        past_quotes = quotes
    market = market_days[day]
    benchmark5 = total_return([market_days[session].get(BENCHMARK) for session in dates[-5:]])
    for symbol, item in market.items():
        points = [market_days[session].get(symbol, {}) for session in dates[-21:-1]]
        volumes = [point.get("volume") for point in points]
        values = [point.get("turnover") for point in points]
        returns = [point.get("relative") for point in points]
        report5 = total_return([market_days[session].get(symbol) for session in dates[-5:]])
        item.update(volume20=sum(volumes)/20 if all(volumes) else 0,
                    turnover20=sum(values)/20 if all(values) else 0,
                    volatility=pstdev(log(value) for value in returns) if all(returns) else None,
                    return5=report5, relative5=benchmark5-report5 if benchmark5 is not None and report5 is not None else None)

    cursor.execute("""SELECT row->>'code', row->>'score'
                      FROM screener_result_snapshots
                      CROSS JOIN LATERAL jsonb_array_elements(rows_json) AS row
                      WHERE mode = 'blackhorse' AND snapshot_date = %s AND computed_at <= %s
                      AND row ?& ARRAY['rev','val','mom','streak_score','chip']""", (day, cutoff))
    factors = {code: score for code, score in cursor.fetchall() if code in symbols}
    return dates, symbols, history, products, nav, market_days, fund_actions, factors
